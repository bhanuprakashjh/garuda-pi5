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


class Follow:
    def __init__(self, enabled=True):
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
        self.command[2] -= float(np.clip(p["offset"] * 1.35, -RATE, RATE)) * dt
        if abs(p["offset"]) > 0.27 or p["depth"] is None:
            self.mode = "turn"
            self.command[:2] = pos[:2]
            self.gap = None
            return
        self.mode = "follow"
        z = p["depth"] / math.cos(p["offset"]) + EYE[0] + 0.125
        self.gap = z if self.gap is None else 0.8 * self.gap + 0.2 * z
        v = np.clip((self.gap - 3) * 1.05, 0.0, 0.90) if self.gap > 3.10 else 0.0
        self.command[:2] += dt * v * np.array([math.cos(yaw), math.sin(yaw)])
        delta = self.command[:2] - pos[:2]
        self.command[:2] = pos[:2] + delta * min(1.0, 0.48 / max(0.001, np.linalg.norm(delta)))
