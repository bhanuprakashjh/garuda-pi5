"""Gazebo-only behaviour driven by stereo pixels and live Basalt estimates."""

import math

import cv2
import numpy as np
from search import RATE, Search

from room import BASE, EYE, FX, WIDTH


def blobs(im):
    colors = [cv2.inRange(im, (193, 0, 0), (255, 108, 62)), cv2.inRange(im, (0, 0, 176), (80, 142, 255))]
    people = []
    for i, mask in enumerate(colors):
        n, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
        for k in range(1, n):
            x, y, w, h, area = map(int, stats[k])
            if area < 240 or h < 16:
                continue
            v = np.mean(im[labels == k], axis=0)
            people.append(
                {
                    "kind": i,
                    "box": [x, y, w, h],
                    "u": float(centers[k][0]),
                    "v": float(centers[k][1]),
                    "emb": (v / np.linalg.norm(v)).tolist(),
                }
            )
    return people


def person_boxes(im):
    """Expand simulated torso detections to include head, limbs and padding."""
    for person in blobs(im):
        x, y, w, h = person["box"]
        yield (x - 32, y - h, w + 64, 4 * h)


def observe(images):
    left, right = map(blobs, images)
    for i, p in enumerate(sorted(left, key=lambda a: a["u"])):
        p.update(id=i + 1, offset=math.atan((p["u"] - WIDTH / 2) / FX), depth=None)
        matches = [
            r
            for r in right
            if r["kind"] == p["kind"] and abs(r["v"] - p["v"]) < 4 and 2.5 < p["u"] - r["u"] < 60
        ]
        if len(matches) == 1:
            d = p["u"] - matches[0]["u"]
            p["depth"] = FX * BASE / d
    return left


class SpeedMatch:
    """Estimate radial walking speed from stereo range and VIO displacement alone."""

    def __init__(self):
        self.samples = []
        self.speed = 0.0

    def lead(self, t, pos, axis, distance, *, buffer=False):
        # Estimate the walker's position in a fixed frame. Differentiating range
        # alone would mistake the vehicle catching up for the walker stopping.
        if self.samples and not 0 < t - self.samples[-1][0] <= 0.20:
            self.samples.clear()
            self.speed = 0.0
        self.samples = [(ts, p) for ts, p in self.samples if t - ts <= 0.46]
        self.samples.append((t, pos + axis * distance))
        dt = np.array([ts - t for ts, p in self.samples])
        ranges = np.array([(p - pos) @ axis for ts, p in self.samples])
        if -dt[0] < 0.25:
            return 0.0
        centered = dt - dt.mean()
        slope = (centered @ ranges) / (centered @ centered)
        # Dampen quantisation noise. Decelerate promptly when range stops growing.
        self.speed = float(np.clip(0.35 * self.speed + 0.65 * slope, 0, 1.5))
        error = float(ranges.mean() - dt.mean() * self.speed - 3.0)
        if self.speed < 0.25 and abs(error) < 0.12:
            return 0.0
        feed = self.speed if self.speed >= 0.25 else 0.0
        # PX4 position setpoint lead in metres, not a direct velocity command.
        # Negative lead is bounded and confined to the empty simulation aisle.
        # Reserve space during motion for detection and braking delay. The
        # reserve vanishes as the walker slows, restoring the 3 m rest target.
        if buffer:
            reserve = 0.6 * feed
            lead = 0.98 * feed + 1.05 * (error - reserve)
            return float(np.clip(lead, -0.30, 1.5))
        return float(np.clip(0.86 * feed + 1.05 * error, -0.30, 1.5))


class Follow:
    def __init__(self, enabled=True, case=None):
        self.policy = case.policy if case else "original"
        self.motion = SpeedMatch()
        self.cap = case.yaw_cap if case else RATE
        self.enabled = enabled
        self.selection = None
        self.search = None
        self.last_offset = 0.0
        self.command = np.zeros(3)
        self.last = None
        self.mode = "acquire"
        self.ask = None
        self.gap = None
        self.reason = ""
        self.confirmed = False
        self.events = []

    def hold(self, why):
        self.reason = why
        self.mode = "hold"

    def update(self, t, pos, yaw, people, click=False):
        dt = min(0.1, t - self.last) if self.last is not None else 0.064
        self.last = t
        if self.mode == "hold":
            return
        if self.selection is None:
            if len(people) != 1:
                return
            self.selection = np.array(people[0]["emb"])
        valid = [p for p in people if self.selection @ p["emb"] >= 0.85]
        if len(valid) > 1:
            self.command[:2] = pos[:2]
            self.hold("ambiguous shirts")
            return
        if (
            len(people) > 1
            and valid
            and any(abs(p["u"] - valid[0]["u"]) < 90 for p in people if p is not valid[0])
        ):
            self.command[:2] = pos[:2]
            self.hold("crossing")
            return
        if self.search is None and not valid:
            self.search = Search(t, -yaw, self.last_offset, self.selection, enabled=self.enabled)
            self.command[:2] = pos[:2]
            self.gap = None
        if self.search is not None:
            s = self.search
            rate = s.step(t, -yaw, people, accept=s.proposal if click else None)
            self.mode = s.state
            self.command[2] -= rate * dt
            if s.state == "ask" and self.ask is None:
                self.ask = t
            if s.state != "ask":
                self.ask = None
            if s.state == "hold":
                self.hold(s.reason)
            if s.state == "recovered":
                self.confirmed = True
                self.search = None
            return
        p = valid[0]
        self.last_offset = p["offset"]
        gain = 2.0 if self.policy in ("matched", "buffer") else 1.35
        requested = -p["offset"] * gain
        if self.policy in ("damped", "yawfix"):
            # A portion of the turn is still pending in PX4. Account for it
            # before integrating the same image error into the heading again.
            pending = math.remainder(self.command[2] - yaw, 2 * math.pi)
            requested = -2.0 * (p["offset"] + 0.65 * pending)
        self.command[2] += float(np.clip(requested, -self.cap, self.cap)) * dt
        if abs(p["offset"]) > 0.27 or p["depth"] is None:
            self.mode = "turn"
            self.command[:2] = pos[:2]
            self.gap = None
            return
        self.mode = "follow"
        z = p["depth"] / math.cos(p["offset"]) + EYE[0] + 0.125
        self.gap = z if self.gap is None else 0.8 * self.gap + 0.2 * z
        policy = self.policy
        if policy in ("matched", "buffer", "damped", "yawfix"):
            bearing = yaw - p["offset"]
            axis = np.array([math.cos(bearing), math.sin(bearing)])
            lead = self.motion.lead(t, pos[:2], axis, z, buffer=policy in ("buffer", "damped"))
            self.command[:2] = pos[:2] + axis * lead
            return
        if policy == "yaw":
            self.command[:2] = 0
            return
        vmax, lead = (1.5, 1.5) if policy == "raised" else (0.90, 0.48)
        v = np.clip((self.gap - 3) * 1.05, 0.0, vmax) if self.gap > 3.10 else 0.0
        self.command[:2] += dt * v * np.array([math.cos(yaw), math.sin(yaw)])
        delta = self.command[:2] - pos[:2]
        self.command[:2] = pos[:2] + delta * min(1.0, lead / max(0.001, np.linalg.norm(delta)))
