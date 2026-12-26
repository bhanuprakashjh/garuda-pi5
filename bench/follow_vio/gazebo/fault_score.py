"""Score the yaw trials with camera faults. Simulator truth and the bridge's own log only."""

import csv
import json
import sys
from pathlib import Path

import numpy as np

from booth_score import booth_measures
from speeds import CASES


def faults(path):
    case = CASES[(path / "scenario.txt").read_text().strip()]
    base = booth_measures(path)
    ticks = [json.loads(line) for line in (path / "bridge.jsonl").read_text().splitlines()]
    rows = [json.loads(line) for line in (path / "trial.jsonl").read_text().splitlines()]
    start = rows[0]["n"] * 1e-9 - rows[0]["t"]
    walking = [k for k in ticks if 0 <= k["t"] <= 7.2 / case.speed]
    frames = {k["frame"]: k["missed"] for k in walking}
    result = dict(
        run=path.name,
        code=case.code,
        walker_mps=case.speed,
        cap_rad_s=case.yaw_cap,
        frames=len(frames),
        missed=sum(frames.values()),
        ticks_without_command_pct=100 * np.mean([k["cmd"] is None for k in walking]),
        peak_error_deg=base["peak_error_deg"],
        left_picture_s=base["first_miss_s"],
        max_command_age_ms=max(k["age"] for k in walking if k["cmd"] is not None),
        turn_ends_ms="",
    )
    if case.freeze:
        # From the last command that saw the person until the first bridge tick without one.
        before = [k for k in ticks if 2.5 < k["t"] < 4.5]
        last = max(k["frame"] for k in before if not k["missed"])
        made = last * 1e-9 - start + 0.1
        ended = min(k["t"] for k in before if k["t"] > made and k["cmd"] is None)
        result["turn_ends_ms"] = 1000 * (ended - made)
        after = [abs(k["out"]["yaw_rate"]) for k in ticks if made + 0.5 < k["t"]]
        assert max(after) == 0.0, "turned again without a click"
    for key in ("vision", "gps", "failsafe", "landed"):
        result[key] = base[key]
    return result


if __name__ == "__main__":
    out = None
    for arg in sys.argv[1:]:
        values = faults(Path(arg))
        if out is None:
            out = csv.DictWriter(sys.stdout, fieldnames=list(values), lineterminator="\n")
            out.writeheader()
        out.writerow(
            {
                k: round(float(v), 2) if isinstance(v, (float, np.floating)) else v
                for k, v in values.items()
            }
        )
