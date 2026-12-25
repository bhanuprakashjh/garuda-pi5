"""Audit exact OAK frame associations and VIO latency. Never outputs vehicle commands."""
import argparse
import json
from bisect import bisect_right
from collections import Counter
from pathlib import Path

import numpy as np

from trail import Poses, period_ns


def timing(poses):
    result = Counter()
    for t in poses.times:
        try:
            poses.at(t,t+90_000_000)
            result["available"] += 1
        except ValueError as e:
            result[str(e)] += 1
    return dict(result)


def bracket(times, stamp, period):
    """Offline frame association. Never span a missing frame, or use a future-only sample."""
    k = bisect_right(times,stamp)-1
    if k < 0:
        return None
    age = stamp-times[k]
    if age == 0:
        return k,k,0.
    if k+1 == len(times):
        # A recent trailing sample is counted separately. No extrapolation.
        return (k,k,0.) if age <= min(period,50_000_000) else None
    span = times[k+1]-times[k]
    if span > 1.5*period:
        return None
    return k,k+1,age/span


def offline_pose(poses, indices):
    """Interpolate translation and shortest-arc rotation for the offline audit only."""
    import cv2
    i,j,f = indices
    a,b = poses.matrices[i],poses.matrices[j]
    if i == j:
        return a
    dt = (poses.times[j]-poses.times[i])/1e9
    rotation = cv2.Rodrigues(a[:3,:3].T @ b[:3,:3])[0]
    delta = b[:3,3]-a[:3,3]
    if np.linalg.norm(delta) > 4*dt or np.linalg.norm(rotation) > 3*dt:
        raise ValueError("pose jump")
    result = a.copy()
    result[:3,:3] = a[:3,:3] @ cv2.Rodrigues(f*rotation)[0]
    result[:3,3] += f*delta
    return result


def associations(frames, rgb, epoch, calibration_id, times, shift_ns, poses=None):
    """Join exact RGB identity to device time. Interpolation is offline only."""
    if not times or any(b<=a for a,b in zip(times,times[1:])):
        raise ValueError("invalid pose times")
    period = period_ns(times)
    index = {}
    for r in rgb:
        if r["seq"] in index:
            raise ValueError("duplicate camera sequence")
        index[r["seq"]] = r
    counts = Counter()
    for f in frames:
        counts["detector_frames"] += 1
        if not f.get("stereo"):
            counts["missing_stereo"] += 1
        oak = f.get("oak") or {}
        if not oak and not f.get("stereo"):
            continue
        r = index.get(oak.get("rgb_seq"))
        if (not r or oak.get("epoch") != epoch or r["host_ns"] != oak.get("capture_ns")
                or oak.get("calibration_id") != calibration_id):
            counts["unmatched_camera"] += 1
            continue
        stamp = r["device_ns"]+shift_ns
        indices = bracket(times,stamp,period)
        if indices is None:
            counts["no_close_pose"] += 1
            continue
        i,j,_ = indices
        if poses is not None:
            try:
                offline_pose(poses, indices)
            except ValueError:
                counts["pose_jump"] += 1
                continue
        counts["bracketed" if i != j else "exact" if times[i] == stamp else "prior_only"] += 1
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
            meta["epoch"],meta["calibration_id"],poses.times,replay["camera_timestamp_shift_ns"],poses)
    print(json.dumps(report,indent=2))
