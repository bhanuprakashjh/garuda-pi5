"""Optional finite handheld capture for bench/oak_vio_convert.py. One OAK owner."""
import json
import queue
import threading
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np


def factory(dai, cal, matrices, distortions, lr, epoch, cid):
    left = dai.CameraBoardSocket.CAM_B
    try:
        imu = cal.getImuToCameraExtrinsics(left, False, dai.LengthUnit.METER)
        unit = "m"
    except TypeError:
        imu = cal.getImuToCameraExtrinsics(left, False)
        unit = "sdk-default (cm, unverified)"
    data = dict(width=640, height=400, epoch=epoch, calibration_id=cid,
                left_to_right_m=lr.tolist(), imu_to_left=np.asarray(imu).tolist(),
                imu_to_left_unit=unit)
    for i, side in enumerate(("left", "right")):
        data[side+"_k"] = matrices[i].tolist()
        data[side+"_d"] = distortions[i].tolist()
    return data


class Recorder:
    """Bound memory and duration. Leave interrupted/overloaded sessions incomplete."""
    def __init__(self, path, calibration, duration_s=30.):
        self.root = Path(path)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.summary = self.root/"session.json"
        self.summary.write_text(json.dumps({"complete": False}))
        (self.root/"calibration.json").write_text(json.dumps(calibration))
        for side in ("left", "right"):
            (self.root/side).mkdir()
        self.pending = queue.Queue(maxsize=1024)
        self.frames = threading.BoundedSemaphore(48)
        self.counts, self.gaps, self.last = Counter(), Counter(), {}
        self.error = None
        self.first_ns, self.last_ns = {}, {}
        self.duration_s = duration_s
        self.end = time.monotonic()+duration_s
        self.closing = threading.Event()
        self.worker = threading.Thread(target=self._write, daemon=True)
        self.worker.start()

    def expired(self):
        return self.error is not None or time.monotonic() >= self.end

    def _add(self, row, image=None):
        name, seq = row["stream"], row["seq"]
        if name in self.last and seq != self.last[name]+1:
            self.gaps[name] += 1
        self.last[name] = seq
        stamp = row["device_ns"]
        self.first_ns.setdefault(name, stamp)
        if name in self.last_ns:
            dt = stamp-self.last_ns[name]
            if dt <= 0 or dt > (100_000_000 if name in ("left","right","rgb") else 20_000_000):
                self.error = f"{name} timestamp discontinuity"
                return
        self.last_ns[name] = stamp
        try:
            self.pending.put_nowait((row, image))
        except queue.Full:
            self.error = "writer backlog"

    def imu(self, name, report):
        if not self.expired():
            self._add(dict(stream=name, seq=int(report.sequence),
                           device_ns=round(report.getTimestampDevice().total_seconds()*1e9),
                           x=float(report.x), y=float(report.y), z=float(report.z)))

    def frame(self, name, packet):
        if name not in ("left","right","rgb") or self.expired():
            return
        row = {k:int(packet[k]) for k in ("seq","device_ns","host_ns")}
        row["stream"] = name
        if name == "rgb":
            self._add(row)  # timestamps only, for linking a track to the pose
            return
        if not self.frames.acquire(blocking=False):
            self.error = "image backlog"
            return
        row["file"] = f"{name}/{row['seq']:08d}.png"
        self._add(row, packet["frame"].getCvFrame().copy())

    def _write(self):
        try:
            with (self.root/"frames.jsonl").open("w") as stereo, (self.root/"imu.jsonl").open("w") as imu, (self.root/"rgb.jsonl").open("w") as rgb:
                while True:
                    try:
                        row, image = self.pending.get(timeout=.05)
                    except queue.Empty:
                        if self.closing.is_set() and self.pending.empty():
                            return
                        continue
                    if image is not None:
                        if not cv2.imwrite(str(self.root/row["file"]),image,[cv2.IMWRITE_PNG_COMPRESSION,1]):
                            raise IOError("image write failed")
                        self.frames.release()
                    stream = stereo if image is not None else rgb if row["stream"]=="rgb" else imu
                    stream.write(json.dumps(row)+"\n")
                    self.counts[row["stream"]] += 1
        except Exception as exc:
            self.error = str(exc)

    def finish_async(self, publish):
        """Finalize after the producer detaches, without blocking the camera loop."""
        def close():
            try:
                result = self.finish()
            except OSError as exc:
                result = dict(complete=False, error=str(exc))
            publish(result)
        thread = threading.Thread(target=close, name="oak-vio-flush", daemon=True)
        thread.start()
        return thread

    def finish(self, interrupted=False):
        self.closing.set()
        self.worker.join(timeout=3.)
        streams = ("accel","gyro","left","right","rgb")
        if self.worker.is_alive():
            self.error = "writer flush timeout"
        # Allow two image periods for endpoint phase and startup. Compare all
        # streams in the device clock to catch short or non-overlapping sessions.
        span = 0.
        if all(name in self.first_ns for name in streams):
            span = (min(self.last_ns.values()) - max(self.first_ns.values())) / 1e9
        if any(self.gaps[name] for name in ("left","right")):
            self.error = self.error or "stereo sequence discontinuity"
        if span < self.duration_s - 2/15 or any(self.counts[name] < 2 for name in streams):
            self.error = self.error or "insufficient shared sensor coverage"
        result = dict(complete=not interrupted and self.error is None, counts=dict(self.counts),
                      discontinuities=dict(self.gaps), shared_span_s=span, requested_s=self.duration_s,
                      error=self.error, interrupted=interrupted)
        tmp = self.root/"session.tmp"
        tmp.write_text(json.dumps(result))
        tmp.replace(self.summary)
        return result
