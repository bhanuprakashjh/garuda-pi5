"""Plan in a stereo-derived horizontal slice of the synthetic room, offline."""

import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from indoor import mission, plan
from room_map import observations
from trail import Poses

ORIGIN = np.array([20, 3])
SIZE = (41, 25)
CELL = 0.25


def evidence(root):
    poses, _, _ = Poses.read(root / "run")
    first = np.linalg.inv(poses.matrices[0])
    hits, clear = Counter(), Counter()
    stride = 5
    for T, xyz in zip(
        poses.matrices[::stride], observations(root / "dataset", root / "run", poses, stride)
    ):
        position = (first @ T)[:2, 3]
        points = xyz @ first[:3, :3].T + first[:3, 3]
        slice_xy = points[abs(points[:, 2]) < 0.30, :2]
        cells, counts = np.unique(
            np.rint(slice_xy / CELL).astype(int) + ORIGIN, axis=0, return_counts=True
        )
        # One vote per view. Ignore isolated disparities. Stop short of the surface.
        start = np.rint(position / CELL).astype(int) + ORIGIN
        seen = set()
        for cell in cells[counts >= 5]:
            hits[tuple(cell)] += 1
            length = int(np.max(abs(cell - start)))
            if length > 1:
                ray = np.rint(np.linspace(start, cell, length + 1)).astype(int)
                seen.update(map(tuple, ray[:-1]))
        clear.update(seen)
    return hits, clear


def occupancy(hits, clear):
    # A hit overrides free rays. Fewer than three views remain unknown.
    def symbol(cell):
        if hits[cell] >= 3:
            return "#"
        return "." if clear[cell] >= 3 and not hits[cell] else "?"

    return ["".join(symbol((x, y)) for x in range(SIZE[0])) for y in range(SIZE[1])]


def make_trajectory(route):
    """Smooth rest-to-rest motion along each straight leg. Fixed camera orientation."""
    xy = (np.asarray(route) - ORIGIN) * CELL
    steps = np.diff(xy, axis=0)
    corners = (
        [0]
        + [i for i in range(1, len(steps)) if not np.array_equal(steps[i], steps[i - 1])]
        + [len(xy) - 1]
    )
    vertices = xy[corners]
    lengths = np.linalg.norm(np.diff(vertices, axis=0), axis=1)
    # Give short lateral moves enough time to accelerate and decelerate.
    knots = np.r_[1.0, 1.0 + 16 * np.cumsum(np.sqrt(lengths)) / np.sqrt(lengths).sum()]

    def pose(t):
        i = max(0, min(len(lengths) - 1, np.searchsorted(knots, t) - 1))
        u = np.clip((t - knots[i]) / (knots[i + 1] - knots[i]), 0.0, 1.0)
        p = vertices[i] + (vertices[i + 1] - vertices[i]) * (10 * u**3 - 15 * u**4 + 6 * u**5)
        return np.array([*p, 0.0]), 0.0, np.eye(3)

    return pose


def evaluate(root, *, replay_route=False, bin_dir=None):
    grid = occupancy(*evidence(root))
    start, goal = (20, 7), (22, 18)
    route = plan(grid, start, goal)
    trial = mission(grid, start, goal)
    loss = mission(grid, start, goal, dropout=15)
    blocked = grid.copy()
    blocked[11] = "?" * SIZE[0]
    stopped = mission(blocked, start, goal)
    # Ground truth geometry is used only for scoring the route.
    obstacles = [(-8.0, 8.0, 4.8), (-0.45, 0.45, 2.6), (2.0, 4.0, 2.1)]
    margin = None
    if route:
        xy = (np.array(route) - ORIGIN) * CELL
        margin = min(
            float(np.min(np.hypot(xy[:, 0] - np.clip(xy[:, 0], lo, hi), xy[:, 1] - y)))
            for lo, hi, y in obstacles
        )
    overlay = [list(row) for row in grid]
    for x, y in route:
        overlay[y][x] = "*"
    for (x, y), letter in [(start, "S"), (goal, "G")]:
        overlay[y][x] = letter
    picture = "\n".join("".join(row) for row in reversed(overlay))
    (root / "route.txt").write_text(picture + "\n")
    result = {
        "route": trial,
        "late_pose": loss,
        "unknown_band": stopped,
        "closest_waypoint_m": round(margin, 3) if margin is not None else None,
    }
    if route and replay_route:
        from synthetic_room import generate, replay, score

        trajectory = make_trajectory(route)
        data, run = root / "pass" / "dataset", root / "pass" / "run"
        generate(data, 25, trajectory)
        replay(data, run, root / "run" / "config.json", bin_dir)
        result["route_replay"] = score(run, trajectory)
    (root / "mission.json").write_text(json.dumps(result, indent=2))
    return picture, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--replay-route", action="store_true")
    parser.add_argument("--bin-dir", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    picture, result = evaluate(args.root, replay_route=args.replay_route, bin_dir=args.bin_dir)
    print(picture)
    print(json.dumps(result, indent=2))
