"""New synthetic stereo and IMU replay over both legs of the mapped route.
The two legs use the survey grid. The ideal trajectory and Basalt estimates stay separate."""

from pathlib import Path
import sys
import json
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "bench/follow_vio"))
from mapped_route import make_trajectory, CELL
from indoor import plan, mission
import synthetic_room as sim

if len(sys.argv) != 3:
    raise SystemExit("Usage: roundtrip.py SURVEY_DIR BASALT_BIN_DIR")
root = Path(sys.argv[1])
out = root / "roundtrip"
if out.exists():
    raise SystemExit("Use a fresh survey directory. The roundtrip output already exists.")
grid = list(reversed((root / "route.txt").read_text().splitlines()))


def cell(c):
    return next((row.index(c), i) for i, row in enumerate(grid) if c in row)


s, g = cell("S"), cell("G")
grid = [row.translate(str.maketrans("SG*", "...")) for row in grid]
outward = plan(grid, s, g)
back = plan(grid, g, s)
if not outward or not back:
    raise SystemExit("No eligible path")
away, home = make_trajectory(outward), make_trajectory(back)


def pose(t):
    return away(t) if t < 18 else home(t - 18)


assert (
    np.linalg.norm(pose(0)[0] - pose(36)[0]) < 1e-9
    and np.linalg.norm(pose(18)[0] - pose(18 - 1e-6)[0]) < 1e-9
)
sim.SECONDS = 36
sim.generate(out / "dataset", 25, pose)
sim.replay(out / "dataset", out / "run", root / "run/config.json", sys.argv[2])
scores = sim.score(out / "run", pose)
blocked = grid.copy()
blocked[11] = "?" * len(grid[11])
r = {
    "outbound": mission(grid, s, g),
    "return": mission(grid, g, s),
    "return_unknown": mission(blocked, g, s),
    "return_delay": mission(grid, g, s, dropout=15),
    "basalt": scores,
    "cell_m": CELL,
    "grid": grid,
    "out_cells": outward,
    "home_cells": back,
}
poses, _, _ = sim.Poses.read(out / "run")
first = np.linalg.inv(poses.matrices[0])
p0 = pose(0)[0]
r["trace"] = []
for stamp, estimate in zip(poses.times, poses.matrices):
    t = stamp / 1e9 - 1
    yz = (first @ estimate)[:3, 3] + p0
    target = pose(t)[0]
    r["trace"].append(
        [round(float(x), 5) for x in (t, *target[:2], *yz[:2], np.linalg.norm(yz - target) * 1000)]
    )
(out / "result.json").write_text(json.dumps(r))
print(json.dumps({k: v for k, v in r.items() if k not in ("trace", "grid", "out_cells", "home_cells")}))
