"""Audit exact OAK frame associations and VIO latency. Never outputs vehicle commands."""
import argparse
import json
from bisect import bisect_right
from collections import Counter
from pathlib import Path

from trail import Poses


def timing(poses):
    result = Counter()
    for t in poses.times:
        try:
            poses.at(t,t+90_000_000)
            result["available"] += 1
        except ValueError as e:
            result[str(e)] += 1
    return dict(result)


def associations(frames, rgb, epoch, calibration_id, times, shift_ns):
    """Exact RGB ID and host timestamp, then nearest prior IMU pose in device time."""
    index = {}
    for r in rgb:
        if r["seq"] in index:
            raise ValueError("duplicate camera sequence")
        index[r["seq"]] = r
    counts = Counter()
    for f in frames:
        counts["detector_frames"] += 1
        oak = f.get("oak") or {}
        r = index.get(oak.get("rgb_seq"))
        if (not r or oak.get("epoch") != epoch or r["host_ns"] != oak.get("capture_ns")
                or oak.get("calibration_id") != calibration_id):
            counts["unmatched_camera"] += 1
            continue
        stamp = r["device_ns"]+shift_ns
        k = bisect_right(times,stamp)-1
        if k < 0 or stamp-times[k] > 50_000_000:
            counts["no_close_pose"] += 1
            continue
        counts["associated"] += 1
        if (f.get("stereo") or {}).get("status") == "ok":
            counts["with_depth"] += 1
            if oak.get("preview_only") is True:
                counts["preview_depth"] += 1
    return dict(counts)


def rows(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--tracks", type=Path)
    args = parser.parse_args()
    poses,n,assumed = Poses.read(args.run)
    report = poses.stats(n,assumed)
    if report["delay_count"]:
        report["at_90_ms"] = timing(poses)
    if args.raw or args.tracks:
        if not (args.raw and args.tracks):
            parser.error("supply both --raw and --tracks")
        meta = json.loads((args.raw/"calibration.json").read_text())
        replay = json.loads((args.run/"replay.json").read_text())
        if not json.loads((args.raw/"session.json").read_text())["complete"]:
            parser.error("incomplete recording")
        if not meta.get("epoch") or replay.get("oak_epoch") != meta["epoch"]:
            parser.error("the VIO run must come from this capture epoch")
        report["alignment"] = associations(rows(args.tracks),rows(args.raw/"rgb.jsonl"),
            meta["epoch"],meta["calibration_id"],poses.times,replay["camera_timestamp_shift_ns"])
    print(json.dumps(report,indent=2))
