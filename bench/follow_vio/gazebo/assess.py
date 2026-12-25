"""Produce portable run summaries, an annotated data plot and a stereo return map."""

import csv
import json
import sys
from pathlib import Path

import cv2
import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from mapping import StereoMap
from room import WALLS
from score import records


def plot(root):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.7))
    fig.subplots_adjust(left=0.065, right=0.976, bottom=0.19, top=0.75, wspace=0.24)
    fig.text(
        0.066,
        0.906,
        "Indoor follow   /   Gazebo + PX4 SITL",
        fontsize=21,
        weight="bold",
        color="#132c43",
    )
    fig.text(
        0.066,
        0.838,
        "GPS off    •    Basalt stereo + IMU    •    Measured against simulator ground truth",
        fontsize=12,
        color="#39536a",
    )
    a, b = axes
    for ax in (a, b):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.grid(alpha=0.18)
        ax.tick_params(length=0, labelcolor="#41576d")
    for name, color, label in [
        ("passive", "#bc562a", "Hold heading"),
        ("active", "#057763", "Active search"),
    ]:
        rows = json.loads((root / name / "scored.json").read_text())
        x = [v["t"] for v in rows]
        y = [v["actual_gap"] for v in rows]
        a.plot(x, y, lw=2.1, color=color, label=label)
    first = next(v["t"] for v in rows if v["mode"] == "grace")
    end = next(v["t"] for v in rows if v["mode"] == "recovered")
    a.axhline(3, ls=":", color="#597182")
    a.axvspan(first, end, color="#e2f4ee")
    a.legend(loc="upper left", frameon=False)
    a.set_xlim(0, 26)
    a.set_ylim(2.2, 5.8)
    a.text((first + end) / 2, 5.40, "Search", ha="center", color="#057763")
    a.set_title("Distance to the walker (m)", loc="left", weight="bold", color="#162F49")
    a.set_xlabel("Seconds from start of walk")
    path = root / "detour"
    rows = json.loads((path / "scored.json").read_text())
    states = {s["t_ns"]: s for s in records(path / "states.jsonl")}
    mapping = StereoMap()
    for row in rows[::6]:
        frame = cv2.imread(str(path / "stereo" / f"{row['n']}.png"))
        mapping.project(np.split(frame[:, :, ::-1], 2, axis=1), row["people"], states[row["n"]])
    pts = mapping.points()
    np.savetxt(root / "results/returns.csv", pts, delimiter=",", header="east_m,north_m", fmt="%.2f")
    for i, (x, y, u, v) in enumerate(WALLS + [(2.66, -0.55, 3.04, 0.55)]):
        b.add_patch(
            Rectangle((x, y), u - x, v - y, color="#d5dee7", label="Scene geometry" if i == 0 else None)
        )
    b.scatter(*pts.T, c="#32649c", s=5, label="Stereo returns")
    b.plot(*np.array([r["truth"][:2] for r in rows]).T, c="#057763", lw=2.5, label="X500 path")
    b.plot(*np.array([r["walker"] for r in rows]).T, c="#bc562a", lw=2.5, label="Walker")
    b.set_title("Barrier bypass seen from above", loc="left", weight="bold", color="#162F49")
    b.axis("equal")
    b.set_aspect("equal", adjustable="box")
    b.set_xlim(-0.6, 9.2)
    b.set_ylim(-3.1, 3.0)
    b.set_xlabel("East (m)")
    b.set_ylabel("North (m)")
    b.legend(ncol=2, loc="upper left", frameon=True, fontsize=9)
    fig.text(
        0.066,
        0.043,
        "The shaded interval includes scripted confirmation. The stereo map accumulates repeated returns after flight. Blank space is unknown.",
        fontsize=10,
        color="#41576d",
    )
    fig.savefig(root / "results/measurements.png", dpi=134)
    plt.close(fig)


def export(root, keys):
    data = []
    for key in keys:
        result = json.loads((root / key / "result.json").read_text())
        result["run"] = key
        data.append(result)
    out = root / "results"
    (out / "measurements.json").write_text(json.dumps(data, indent=2))
    with (out / "summary.csv").open("w") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["run"] + sorted(set.union(*(set(d) for d in data)) - {"run", "events"}),
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(data)


if __name__ == "__main__":
    cv2.setNumThreads(2)
    root = Path.cwd()
    (root / "results").mkdir(exist_ok=True)
    plot(root)
    export(root, sys.argv[1:])
