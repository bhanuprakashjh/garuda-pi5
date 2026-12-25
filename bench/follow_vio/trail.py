"""Offline alignment of Basalt odometry and frame-matched OAK stereo observations."""
import json
import math
import sys
from bisect import bisect_right
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "garuda-vio"))
from vio_calibration import pose_matrix, POSE_KEYS


def transform(position, quaternion):
    if len(position) != 3 or len(quaternion) != 4:
        raise ValueError("pose dimensions")
    return pose_matrix(dict(zip(POSE_KEYS, [*position, *quaternion])))


def ns(value):
    if type(value) is not int or value < 0:
        raise ValueError("invalid timestamp")
    return value


def period_ns(times):
    """Estimate nominal spacing once. Gaps must not relax the limit past 15 Hz."""
    return min(66_666_667, round(float(np.median(np.diff(times))))) if len(times)>1 else 33_333_333


class Poses:
    """One gravity-aligned odometry epoch. No cross-epoch extrapolation."""
    def __init__(self, states):
        self.times, self.matrices, self.delays = [], [], []
        for s in states:
            t = ns(s["t_ns"])
            if self.times and t <= self.times[-1]:
                raise ValueError("duplicate or reversed pose time")
            T = transform(s["p"], s["q"])
            delay = s.get("delay_ms")
            if delay is not None and (not math.isfinite(delay) or delay < 0):
                raise ValueError("invalid arrival delay")
            self.times.append(t)
            self.delays.append(delay)
            self.matrices.append(T)
        if len(self.times) < 2:
            raise ValueError("insufficient poses")
        self.period = period_ns(self.times)

    def at(self, capture, decision):
        """Use an already available past sample. Reject jumps and stale data."""
        if not 0 <= ns(decision) - ns(capture) <= 200_000_000:
            raise ValueError("stale observation")
        i = bisect_right(self.times, capture) - 1
        if i < 1:
            raise ValueError("no pose history")
        t = self.times[i]
        if self.delays[i] is None or self.delays[i-1] is None:
            raise ValueError("unknown pose delay")
        if any(self.times[k] + round(self.delays[k]*1e6) > decision for k in (i-1, i)):
            raise ValueError("pose not available")
        dt = (t-self.times[i-1])/1e9
        if (capture-t > max(50_000_000, self.period) or decision-t > 200_000_000
                or dt*1e9 > max(50_000_000, 1.5*self.period)):
            raise ValueError("pose gap")
        a, b = self.matrices[i-1:i+1]
        angle = math.acos(np.clip((np.trace(a[:3,:3].T @ b[:3,:3])-1)/2, -1, 1))
        if np.linalg.norm(a[:3,3]-b[:3,3]) > 4*dt or angle > 3*dt:
            raise ValueError("pose jump")
        return b

    @classmethod
    def read(cls, path):
        path = Path(path)
        if (path/"poses.jsonl").exists():
            info = json.loads((path/"summary.json").read_text())
            if info["runner_exit"] != 0 or info["stopped_by"] not in ("time", "end of input"):
                raise ValueError("incomplete VIO run")
            if info["mode"] != "camera" or info["delay_measured_from"] != "camera exposure (host clock)":
                raise ValueError("need exposure-relative delay")
            with (path/"poses.jsonl").open() as stream:
                poses = cls(json.loads(line) for line in stream if line.strip())
            if len(poses.times) != info["counts"]["states"]:
                raise ValueError("state count mismatch")
            return poses, info["counts"]["pairs_sent"], info["calibration"]["assumed"]
        replay = json.loads((path/"replay.json").read_text())
        rows = np.loadtxt(path/"trajectory.txt", ndmin=2)
        if rows.shape != (replay["poses"], 8):
            raise ValueError("bad TUM shape")
        poses = cls(dict(t_ns=round(row[0]*1e9), p=row[1:4], q=row[4:]) for row in rows)
        return poses, replay["image_pairs"], ["unverified replay calibration"]

    def stats(self, pairs, assumptions):
        p = np.array([x[:3,3] for x in self.matrices])
        gaps = np.diff(self.times)/1e6
        delay = [d for d in self.delays if d is not None]
        return dict(poses=len(p), pairs=pairs, duration_s=round(float(sum(gaps))/1000, 3),
                    max_gap_ms=round(float(max(gaps)), 3),
                    delay_count=len(delay),
                    p95_ms=round(float(np.percentile(delay,95)),3) if delay else None,
                    endpoint_m=round(float(np.linalg.norm(p[-1]-p[0])),4),
                    assumptions=assumptions)


def locate(T_world_imu, rig, obs):
    """Pinhole, undistorted image, optical-axis depth in metres at the ROI."""
    block = obs["stereo"]
    pair = block.get("pair") or {}
    if (pair.get("epoch") != obs["epoch"] or pair.get("rgb_seq") != obs["seq"]
            or rig["epoch"] != obs["epoch"]):
        raise ValueError("different frame")
    if (block.get("calibration_id") != rig["calibration_id"]
            or not rig["calibration_id"] or block["depth_reference_frame"] != rig["frame"]
            or rig["frame"] in (None,"","unverified") or rig["model"] != "undistorted_pinhole"):
        raise ValueError("different geometry")
    if (block["status"] != "ok" or block["measurement_qualified"] is not True
            or block["preview_only"] is not False
            or not abs(block["pair_skew_ns"]) <= 20_000_000):
        raise ValueError("depth not qualified")
    fx, fy, cx, cy = rig["intrinsics"]
    width, height = rig["resolution"]
    u, v = obs["pixel"]
    z = block["z_m"]
    if (not np.isfinite([fx,fy,cx,cy,u,v,z,width,height]).all()
            or not (min(fx,fy)>0 and .8 <= z <= 12 and 0 <= u < width and 0 <= v < height)):
        raise ValueError("invalid projection")
    camera = T_world_imu @ pose_matrix(rig["T_imu_camera"])
    return (camera @ np.array([(u-cx)*z/fx, (v-cy)*z/fy, z, 1.]))[:3]


class Trail:
    """Follow a polyline by arc length in an empty, horizontal virtual scene."""
    def __init__(self, gap=3.):
        if not math.isfinite(gap) or gap <= 0:
            raise ValueError("invalid gap")
        self.gap = gap
        self.clear()

    def clear(self):
        self.path = []
        self.provisional = False
        self.previous = None

    def update(self, obs, poses, rig):
        try:
            t = ns(obs["t_ns"])
            if self.previous and self.context != (obs["epoch"],rig["calibration_id"]):
                raise ValueError("session changed")
            if not (obs["identity_confirmed"] is True and obs["ambiguous"] is False
                    and obs["coasting"] is False and obs["clear"] is True):
                raise ValueError("unverified or blocked")
            if self.previous is None:
                if obs.get("selected") is not True:
                    raise ValueError("selection required")
            else:
                if obs["seq"] <= self.previous[1] or not 0 < t-self.previous[2] <= 200_000_000:
                    raise ValueError("track time gap")
                if obs.get("selected") is True:
                    self.clear()
                elif obs["id"] != self.previous[0]:
                    raise ValueError("track changed")
            if type(obs["id"]) is not int or obs["id"] < 0:
                raise ValueError("invalid track")
            ns(obs["seq"])
            T = poses.at(t, obs["decision_ns"])
            point = locate(T, rig, obs)[:2]
            if self.previous:
                delta = np.linalg.norm(point-self.previous[3])
                if delta > .12+3*(t-self.previous[2])/1e9:
                    raise ValueError("target jump")
            elif obs.get("initial_corridor_clear") is True:
                # In an explicitly clear synthetic corridor, initialise the straight
                # segment to the selected walker. Otherwise wait for a full trail.
                self.path.append(T[:2,3].copy())
            # Smooth only the world-space breadcrumb. Preserve raw motion checks,
            # instantaneous target bearing and all hold conditions above.
            breadcrumb = (self.previous[3]+point)*.5 if self.previous else point
            self.context = obs["epoch"],rig["calibration_id"]
            self.previous = (obs["id"], obs["seq"], t, point)
        except (ValueError, TypeError, KeyError, OverflowError, AttributeError) as error:
            self.clear()
            return str(error), None, None

        # Replace the provisional endpoint each frame. Small oscillations within
        # the 20 cm noise band cannot accumulate metres of fictitious path length.
        if self.provisional:
            self.path.pop()
        self.provisional = bool(self.path) and np.linalg.norm(breadcrumb-self.path[-1]) <= .20
        if obs.get("selected") is True:
            self.provisional = True
        self.path.append(breadcrumb)
        remaining = self.gap
        for i in range(len(self.path)-1, 0, -1):
            delta = self.path[i-1] - self.path[i]
            length = np.linalg.norm(delta)
            if length > 0 and length >= remaining:
                goal = self.path[i] + delta*(remaining/length)
                self.path = self.path[i-1:]
                if np.linalg.norm(point-goal) < .8*self.gap:
                    self.clear()
                    return "folded path", point, None
                return "trail", point, goal
            remaining -= length
        return "building path", point, None
