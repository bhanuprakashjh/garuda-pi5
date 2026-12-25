"""Stereo evidence in the Basalt frame. Simulator geometry is never read here."""

import cv2
import numpy as np

from perception import transform
from room import BASE, EYE, FX, HEIGHT, WIDTH


class StereoMap:
    def __init__(self):
        self.match = cv2.StereoSGBM_create(
            0,
            64,
            5,
            P1=200,
            P2=800,
            uniquenessRatio=12,
            disp12MaxDiff=1,
            speckleWindowSize=65,
            speckleRange=2,
        )
        self.hits = {}
        self.frames = 0
        self.rays = []

    def project(self, images, people, state):
        self.frames += 1
        a, b = [cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in images]
        disparity = self.match.compute(a, b).astype(float) / 16
        for person in people:
            x, y, w, h = person["box"]
            disparity[max(0, y - h) :, max(0, x - 20) : x + w + 20] = 0
        v, u = np.mgrid[:HEIGHT:4, :WIDTH:4]
        d = disparity[::4, ::4]
        keep = (d > 4.5) & (d < 58)
        z = FX * BASE / d[keep]
        body = (
            np.column_stack((z, -z * (u[keep] - WIDTH / 2) / FX, -z * (v[keep] - HEIGHT / 2) / FX)) + EYE
        )
        mat = transform(state["p"], state["q"])
        world = body @ mat[:3, :3].T + mat[:3, 3]
        band = world[(world[:, 2] > 0.77) & (world[:, 2] < 1.68), :2]
        cells, counts = np.unique(np.rint(band / 0.10).astype(int), axis=0, return_counts=True)
        for x, y in cells[counts >= 3]:
            cell = (int(x), int(y))
            self.hits[cell] = self.hits.get(cell, 0) + 1
        if self.frames <= 10:
            self.rays.append(band)
        return band

    def points(self, minimum=3):
        return np.array([k for k, v in self.hits.items() if v >= minimum], float).reshape(-1, 2) * 0.1

    def detour(self):
        # Survey from rest, before moving along the initial +X corridor.
        # Require positive stereo observations past the obstacle on the selected side.
        points = self.points()
        x, y = points.T
        front = points[(x > 1.3) & (x < 3.2) & (abs(y) < 0.80)]
        if len(front) < 4:
            return []
        near = float(np.median(front[:, 0]))
        far = np.vstack(self.rays)
        at_wall = far[:, 1] * near / np.maximum(far[:, 0], 0.2)
        for sign in (1, -1):
            side = sign * max(1.2, float(np.max(sign * front[:, 1])) + 0.6)
            if np.any((x > 1.0) & (x < near + 1.2) & (np.abs(y - side) < 0.50)):
                continue
            if np.sum((far[:, 0] > near + 0.75) & (abs(at_wall - side) < 0.36)) < 16:
                continue
            return [[near - 1.55, side], [near + 1.15, side], [near + 1.6, 0.22 * sign]]
        return []
