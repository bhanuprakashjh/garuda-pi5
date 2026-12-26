"""Live stereo and IMU pipe to Basalt. Accepts Gazebo sensor messages only."""

import json
import math
import queue
import struct
import subprocess as sp
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import cv2
import numpy as np

from room import BASE, EYE, FX, HEIGHT, WIDTH

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB.parent)]
from oak_vio_convert import basalt_calibration
from trail import transform


def mask_people(mono, boxes):
    """Soft-fill the union of full person boxes on a VIO-only grayscale copy."""
    height, width = mono.shape
    weights = np.zeros_like(mono)
    for x, y, w, h in boxes:
        if w > 0 and h > 0:
            weights[max(0, y) : max(0, y + h), max(0, x) : max(0, x + w)] = 255
    if not np.any(weights):
        return
    weights = cv2.GaussianBlur(cv2.resize(weights, (160, 100)), (15, 15), 4)
    alpha = cv2.resize(weights, (width, height)).astype(np.float32) / 255
    mono[:] = mono * (1 - alpha) + 90 * alpha


def calibration():
    right = np.eye(4)
    right[0, 3] = -BASE
    body = np.eye(4)
    body[:3, :3] = [[0, 0, 1], [-1, 0, 0], [0, -1, 0]]
    body[:3, 3] = EYE
    K = [[FX, 0, WIDTH / 2], [0, FX, HEIGHT / 2], [0, 0, 1]]
    return basalt_calibration(
        {
            "width": WIDTH,
            "height": HEIGHT,
            "left_to_right_m": right.tolist(),
            "imu_to_left": np.linalg.inv(body).tolist(),
            "imu_to_left_unit": "m",
            "left_k": K,
            "right_k": K,
        },
        250,
    )


def stamp(msg):
    s = msg.header.stamp
    return s.sec * 10**9 + s.nsec


class Pipeline:
    def __init__(self, node, binary, instance, mask=False):
        self.mask = mask
        from gz.msgs10.image_pb2 import Image
        from gz.msgs10.imu_pb2 import IMU
        from gz.msgs10.odometry_with_covariance_pb2 import (
            OdometryWithCovariance as Odom,
        )

        self.Odom = Odom
        self.pub = node.advertise(f"/model/x500_{instance}/odometry_with_covariance", Odom)
        Path("calib.json").write_text(json.dumps(calibration()))
        self.files = ExitStack()
        self.proc = sp.Popen(
            [
                binary,
                "--cam-calib",
                "calib.json",
                "--config-path",
                LAB / "simulation_config.json",
                "--num-threads",
                "4",
            ],
            stdout=sp.PIPE,
            stdin=sp.PIPE,
            stderr=self.files.enter_context(open("vio.err", "w")),  # noqa: SIM115 - ExitStack owns the stream
        )
        self.proc.stdin.write(b"GVIO1\n")
        Path("camera").mkdir()
        self.state = None
        self.latest = None
        self.frame = None
        self.counts = [0, 0, 0, 0, 0]
        self.tick = 0
        self.blocked = self.dark = 0
        self.data = queue.Queue()
        self.record = self.files.enter_context(open("states.jsonl", "w", buffering=1))  # noqa: SIM115 - ExitStack owns the stream
        self.log = self.files.enter_context(open("pipeline.log", "w", buffering=1))  # noqa: SIM115 - ExitStack owns the stream
        self.on = True
        self.workers = [threading.Thread(target=f, daemon=True) for f in (self.feed, self.outputs)]
        for th in self.workers:
            th.start()
        for i, name in enumerate(["left", "right"]):
            node.subscribe(Image, "/oak/" + name, lambda m, k=i: self.data.put((k, m)))
        node.subscribe(
            IMU,
            f"/world/default/model/x500_{instance}/link/base_link/sensor/imu_sensor/imu",
            lambda m: self.data.put((2, m)),
        )

    def feed(self):
        cache = {}
        last = 0
        self.t0 = None
        while self.on:
            entry = self.data.get()
            if entry is None:
                break
            i, m = entry
            self.counts[i] += 1
            n = stamp(m)
            if i == 2:
                if n <= self.tick:
                    continue
                self.tick = n
                if self.t0 is None:
                    self.t0 = n
                if n - self.t0 < 700000000:
                    continue
                g, a = m.angular_velocity, m.linear_acceleration
                self.proc.stdin.write(struct.pack("<cq6d", b"I", n, g.x, g.y, g.z, a.x, a.y, a.z))
            else:
                cache.setdefault(n, [None, None])[i] = m.data
            if self.t0 is None:
                continue
            for t in sorted(cache):
                if t <= last or t < self.dark or t < self.t0 + 1000000000 or t < self.tick - 200000000:
                    del cache[t]
                elif t <= self.tick and all(cache[t]):
                    images = [np.frombuffer(b, np.uint8).reshape(HEIGHT, WIDTH, 3) for b in cache.pop(t)]
                    grey = [cv2.cvtColor(im, cv2.COLOR_RGB2GRAY) for im in images]
                    if self.mask:
                        from follow import person_boxes

                        for rgb, mono in zip(images, grey):
                            mask_people(mono, person_boxes(rgb))
                    self.proc.stdin.write(struct.pack("<cqHHB", b"F", t, WIDTH, HEIGHT, 2))
                    for frame in grey:
                        self.proc.stdin.write(frame.tobytes())
                    self.proc.stdin.flush()
                    last = t
                    self.counts[3] += 1
                    self.frame = (t, images)
                    if not cv2.imwrite(
                        f"camera/{t}.jpg", images[0][:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 90]
                    ):
                        raise OSError("recording failed")
                    if self.counts[3] == 10:
                        cv2.imwrite("left.png", images[0][:, :, ::-1])
        self.proc.stdin.write(b"E")
        self.proc.stdin.close()

    def delay(self, seconds):
        """Fault injection: every pose of the coming seconds arrives late, as from a busy solver."""
        self.blocked = self.tick + round(seconds * 1e9)

    def darken(self, seconds):
        """Fault injection: both cameras deliver nothing for that long, the gyro goes on."""
        self.dark = self.tick + round(seconds * 1e9)

    def outputs(self):
        for line in self.proc.stdout:
            while self.on and self.tick < self.blocked:
                time.sleep(0.002)
            if not line.startswith(b'{"type":"state"'):
                self.log.write(line.decode(errors="replace"))
                continue
            state = json.loads(line)
            n = state["t_ns"]
            state["received_ns"] = self.tick
            self.record.write(json.dumps(state) + "\n")
            p, q = state["p"], state["q"]
            if not np.all(np.isfinite([*p, *q, *state["v"]])):
                continue
            mat = transform(p, q)
            v = mat[:3, :3].T @ state["v"]
            if self.tick - n > 180000000:
                continue
            m = self.Odom()
            m.header.stamp.sec, m.header.stamp.nsec = divmod(n, 10**9)
            pose = m.pose_with_covariance.pose
            pose.position.x, pose.position.y, pose.position.z = p
            pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w = q
            lin = m.twist_with_covariance.twist.linear
            lin.x, lin.y, lin.z = v
            for field in (m.pose_with_covariance, m.twist_with_covariance):
                field.covariance.data.extend((np.eye(6) * 0.0025).ravel().tolist())
            self.pub.publish(m)
            self.state = state
            self.latest = (n, np.array(p), math.atan2(mat[1, 0], mat[0, 0]))
            self.counts[4] += 1

    def close(self):
        self.on = False
        self.data.put(None)
        try:
            self.proc.wait(timeout=4)
        except sp.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        for th in self.workers:
            th.join(1)
        self.files.close()
        Path("counts.json").write_text(json.dumps(self.counts))
