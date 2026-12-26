"""Indoor survey and route follower. Simulation only. No simulator truth input."""

import itertools
import json
import math
import time
from pathlib import Path

import numpy as np
from mapping import StereoMap
from pymavlink.dialects.v20 import common as mav

CELL = 0.20
LIMIT = 180_000_000
TARGETS = {
    "survey-loop": [(2.4, 0.0), (2.4, 1.4)],
    "survey-wall": [(2.4, 0.0)],
    "survey-change": [(2.6, 0.0)],
    "survey-stale": [(2.6, 0.0)],
    "survey-unknown": [(2.4, 0.0)],
    "survey-stall": [(2.4, 0.0), (2.4, 1.4)],
    "survey-outage": [(2.4, 0.0)],
    "survey-dark": [(2.4, 0.0)],
}
# Injected interruptions: (when it may start, seconds). The solver answers late, or in
# "survey-dark" the cameras deliver nothing while the gyro goes on.
DELAYS = {
    "survey-stall": [
        (lambda t, phase, home: phase == "scan" and t > 6, 0.45),
        (lambda t, phase, home: phase == "out" and home > 0.8, 0.45),
    ],
    "survey-outage": [(lambda t, phase, home: phase == "out" and home > 0.8, 2.5)],
    "survey-dark": [(lambda t, phase, home: phase == "out" and home > 0.8, 2.5)],
}


def stale(now, stamp):
    return abs(now - stamp) > LIMIT


def wrap(a):
    return math.remainder(a, 2 * math.pi)


def scan_heading(work):
    """One turn at 0.46 rad/s by the mission's own clock, which a pause can hold below zero."""
    return min(2 * math.pi, max(0.0, work * 0.46))


class PoseGate:
    """Decides on every camera frame whether the pose estimate can be flown on.

    The solver sometimes answers late, or frames go missing, and both catch up by themselves. The
    mission then holds until poses have arrived without a gap for SETTLE seconds. It ends when
    the pose stays away or drops out again and again, and at any time when the pose moves farther
    than the vehicle can have, in one step or since the interruption began."""

    LATE, TOTAL, SETTLE, REPEATS = 1.0, 2.0, 0.5, 3
    SPEED, TURN = 0.5, 0.5  # m/s and rad/s, just above what the mission commands
    GAP = LIMIT * 1e-9  # seconds between two frames that still count as continuous

    def __init__(self):
        self.ok = self.before = None  # last good (time, position, heading); the one before the hold
        self.t = self.since = self.fresh = None
        self.spot = None  # where to hold: the last good position before the interruption
        self.count, self.paused = 0, 0.0

    def check(self, t, old, pos, yaw):
        """True: go on. False: hold here. Raises when the interruption is not a short one."""
        dt = 0.0 if self.t is None else t - self.t
        self.t = t
        if self.ok is None:
            if old:
                raise ValueError("no pose yet")
            self.ok = (t, np.array(pos), yaw)
        if self.since is None and (old or dt > self.GAP):
            self.since, self.before, self.fresh = t, self.ok, None
            self.spot = self.ok[1]
            self.count += 1
            if self.count > self.REPEATS:
                raise ValueError(("pose interrupted too often", t, self.count))
        if t - self.ok[0] > self.LATE or (self.since is not None and t - self.since > self.TOTAL):
            raise ValueError(("pose interrupted too long", t, t - self.ok[0]))
        if old:
            self.fresh = None
        else:
            for then, where, heading in (self.ok,) if self.since is None else (self.ok, self.before):
                moved, turned = np.linalg.norm(pos - where), abs(wrap(yaw - heading))
                if moved > 0.15 + self.SPEED * (t - then) or turned > 0.10 + self.TURN * (t - then):
                    raise ValueError(("pose came back elsewhere", t, moved, turned))
            self.ok = (t, np.array(pos), yaw)
            if self.since is not None:
                if self.fresh is None or dt > self.GAP:
                    self.fresh = t
                if t - self.fresh >= self.SETTLE:
                    self.since = None
        if self.since is not None:
            self.paused += dt
        return self.since is None


class Evidence:
    """Votes per camera pair on a 20 cm horizontal grid, unknown by default."""

    def __init__(self):
        self.hit = np.zeros((81, 81), np.int32)
        self.clear = np.zeros_like(self.hit)

    def add(self, origin, points):
        if len(points) == 0:
            return 0
        cells, n = np.unique(np.rint(points / CELL).astype(int), axis=0, return_counts=True)
        cells = cells[(n >= 6) & (np.abs(cells).max(axis=1) < 40)]
        if len(cells) == 0:
            return 0
        self.hit[tuple((cells + 40).T)] += 1
        # Stop each free-space observation at least 30 cm before the surface.
        d = cells - origin / CELL
        mag = np.linalg.norm(d, axis=1)
        k = np.arange(0, 45, 0.5)
        ii, jj = np.where(k[None, :] < mag[:, None] - 1.5)
        ray = np.rint(origin / CELL + d[ii] * ((k[jj] / mag[ii])[:, None])).astype(int) + 40
        self.clear[tuple(ray.T)] += 1
        return len(cells)

    def grid(self):
        return np.where(self.hit >= 3, 2, np.where(self.clear >= 3, 1, 0))

    def why(self, a, b):
        # Certify the whole line in the horizontal slice, including the end caps.
        start, end = np.asarray(a), np.asarray(b)
        points = np.linspace(start, end, 1 + max(1, math.ceil(np.linalg.norm(end - start) / 0.08)))
        ij = np.rint(points / CELL).astype(int) + 40
        offsets = np.argwhere(np.ones((7, 7), bool)) - 3
        offsets = offsets[np.linalg.norm(offsets, axis=1) <= 3.01]
        ix = (ij[:, None, :] + offsets).reshape(-1, 2)
        if np.any((ix < 0) | (ix >= 81)):
            return "unknown"
        sampled = self.grid()[tuple(ix.T)]
        if np.any(sampled == 2):
            return "occupied"
        if np.any(sampled == 0):
            return "unknown"
        return ""

    def save(self, name):
        Path(name).write_text(
            json.dumps(
                {
                    "cell_m": CELL,
                    "origin_index": 40,
                    "axes": "rows north increasing, columns east increasing",
                    "codes": ["unknown", "observed clear", "occupied"],
                    "grid": self.grid().T.tolist(),
                }
            )
        )


def validate_request(request):
    """Allow only one or two short, local SITL waypoints. Never import a clearance map."""
    if (
        not isinstance(request, dict)
        or request.get("kind") != "sitl-request"
        or request.get("version") != "CHN-INDOOR-1.0"
        or request.get("map") != "loop-v1"
    ):
        raise ValueError("invalid route format")
    pts = request.get("cells")
    if not isinstance(pts, list) or not 1 <= len(pts) <= 2:
        raise ValueError("expected one or two stops")
    xyz = []
    last = (0, 0)
    distance = 0
    for pt in pts:
        if (
            not isinstance(pt, list)
            or len(pt) != 2
            or not all(type(i) is int and abs(i) <= 20 for i in pt)
        ):
            raise ValueError("invalid coordinates")
        leg = math.dist(last, pt)
        distance += leg
        if leg < 2 or distance > 20 or pt == [0, 0]:
            raise ValueError("outside route limits")
        last = pt
        xyz.append([x / 5 for x in pt])
    return xyz


def fly(vio, move, px, rx, port, scenario, system, request=None):
    if rx.getsockname()[0] != "127.0.0.1":
        raise ValueError("loopback only")
    # Fixed waypoint requests in a local frame. The planner receives no wall positions.
    if scenario == "survey-plan":
        stops = validate_request(request)
        Path("input-plan.json").write_text(
            json.dumps({k: request[k] for k in ("kind", "version", "map", "cells")})
        )
    else:
        stops = TARGETS[scenario]
    route = np.array([(0.0, 0.0), *stops])
    Path("request.json").write_text(json.dumps(route.tolist()))
    plan = np.vstack((route, route[-2::-1]))
    sensor = StereoMap()
    survey = Evidence()
    enc = mav.MAVLink(None, srcSystem=245, srcComponent=191)
    start = vio.tick + 2_500_000_000
    last = repeated = 0
    frame = 0
    last_read = None
    phase = "prepare"
    switched = False
    target = 1
    cmd = np.zeros(2)
    angle = 0.0
    phase_t = 0.0
    reason = ""
    aligned = None
    gate = PoseGate()
    delays = list(DELAYS.get(scenario, []))
    deadline = time.monotonic() + 230

    def send(stamp):
        packet = enc.set_position_target_local_ned_encode(
            int(stamp // 10**6),
            system,
            1,
            mav.MAV_FRAME_LOCAL_NED,
            0x9F8,
            cmd[1],
            cmd[0],
            -1.35,
            0,
            0,
            0,
            0,
            0,
            0,
            wrap(math.pi / 2 - angle),
            0,
        )
        rx.sendto(packet.pack(enc), ("127.0.0.1", port))
        enc.seq = (enc.seq + 1) % 256

    with open("mission.jsonl", "w", buffering=1) as f:
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("mission clock")
            n, images = vio.frame
            if n == last:
                now = vio.tick
                if now - n > PoseGate.LATE * 1e9:
                    raise ValueError(("no camera frames", (now - n) * 1e-9))
                # Frames are late: hold here now. The last command may lie half a metre ahead.
                if gate.ok is not None and now - n > LIMIT and now - repeated >= 50_000_000:
                    if phase in ("align", "out", "return"):
                        cmd = gate.ok[1][:2].copy()
                    send(now)
                    repeated = now
                time.sleep(0.001)
                continue
            t = (n - start) * 1e-9
            dt = min(0.10, (n - last) * 1e-9)
            last = n
            ts, pos, yaw = vio.latest
            consumer_ts = ts
            if not 1.0 < pos[2] < 1.72:
                raise ValueError(("height invalid", t, pos))
            holding = not gate.check(t, stale(n, ts), pos, yaw)
            work = t - gate.paused  # the mission's own clock
            if holding:
                aligned = None
                if phase in ("align", "out", "return"):
                    cmd = gate.spot[:2].copy()
            if delays and delays[0][0](t, phase, np.linalg.norm(pos[:2])):
                (vio.darken if scenario == "survey-dark" else vio.delay)(delays.pop(0)[1])
            previous = phase
            frame += 1
            if phase == "prepare" and t >= 0:
                phase = "scan"
            if phase == "scan" and not holding:
                angle = scan_heading(work)
            state = vio.state
            if frame % 3 == 0 and phase not in ("prepare", "stop", "home") and not stale(n, state["t_ns"]):
                points = sensor.project(images, [], state)
                if survey.add(np.asarray(state["p"][:2]), points) >= 4:
                    last_read = t
            if phase == "scan" and not holding and work > 15.5 and abs(wrap(yaw)) < 0.08:
                if scenario == "survey-unknown":
                    # Simulate a blind strip across the first leg at 1.2 m.
                    survey.clear[46, :] = 0
                survey.save("survey.json")
                phase = "align"
                for a, b in itertools.pairwise(route):
                    reason = survey.why(a, b)
                    if reason:
                        phase = "stop"
                        break
            if phase in ("align", "out", "return") and not holding:
                a, b = plan[target - 1], plan[target]
                desired = math.atan2(*(b - a)[::-1])
                angle += float(np.clip(wrap(desired - angle), -0.5 * dt, 0.5 * dt))
                error = abs(wrap(desired - yaw))
                delta = b - pos[:2]
                dist = np.linalg.norm(delta)
                if phase == "align":
                    if error > 0.10:
                        aligned = None
                    elif aligned is None:
                        aligned = t
                    elif t - aligned > 0.9:
                        phase = "out" if target < len(route) else "return"
                if phase in ("out", "return"):
                    reason = survey.why(pos[:2], b)
                    if last_read is None or t - last_read > 0.55:
                        reason = "missing depth"
                    if error > 0.28:
                        reason = "heading"
                    if scenario == "survey-stale" and np.linalg.norm(pos[:2]) > 0.8:
                        # Fault at the mission consumer only. Estimator continues feeding SITL.
                        consumer_ts -= 350_000_000
                    if stale(n, consumer_ts):
                        reason = "stale pose"
                    if reason:
                        phase = "stop"
                        cmd = pos[:2].copy()
                    elif dist < 0.115 and np.linalg.norm(vio.state["v"][:2]) < 0.16:
                        cmd = b.copy()
                        target += 1
                        aligned = None
                        if target == len(plan):
                            phase = "home"
                        else:
                            phase = "align"
                            if scenario == "survey-change" and target == len(route):
                                move("walker", (1.05, 0.0, 0.0))
                    else:
                        # Bound the setpoint lead and walk it towards the requested point.
                        step = b - cmd
                        cmd += step * min(1.0, 0.48 * dt / max(0.001, np.linalg.norm(step)))
                        lead = cmd - pos[:2]
                        cmd = pos[:2] + lead * min(1.0, 0.49 / max(0.001, np.linalg.norm(lead)))
            if phase != previous:
                phase_t = t
                print(round(t, 2), phase, target, reason, pos, yaw, flush=True)
            if work > 74 and phase not in ("home", "stop"):
                raise TimeoutError("route timeout")
            send(n)
            if not switched and t >= -1.1:
                px("commander mode offboard")
                switched = True
            f.write(
                json.dumps(
                    {
                        "n": n,
                        "t": t,
                        "ts": ts,
                        "consumer_ts": consumer_ts,
                        "pos": pos.tolist(),
                        "yaw": yaw,
                        "cmd": [*cmd, angle],
                        "phase": phase,
                        "holding": holding,
                        "reason": reason,
                        "target": target,
                        "depth_t": last_read,
                    }
                )
                + "\n"
            )
            if phase in ("home", "stop") and t - phase_t >= 2.0:
                survey.save("end-map.json")
                break
