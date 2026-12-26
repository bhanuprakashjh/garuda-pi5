"""Independent mission acceptance checks. Reads vehicle truth only after PX4 has exited."""

import json
import sys
from pathlib import Path

import numpy as np
from pyulog import ULog

from room import survey_walls
from score import records, summarize
from survey import TARGETS, validate_request

EXPECTED = {
    "survey-plan": "home",
    "survey-loop": "home",
    "survey-stale": "stale pose",
    "survey-wall": "occupied",
    "survey-change": "occupied",
    "survey-unknown": "unknown",
    "survey-stall": "home",
    "survey-outage": "landed early",
    "survey-dark": "landed early",
}


def outage(path, report):
    """The pose or the pictures stay away: the mission must end by itself, on the way out, and land."""
    why = (path / "aborted.txt").read_text() if (path / "aborted.txt").exists() else ""
    rows = records(path / "mission.jsonl")
    dark = report["scenario"] == "survey-dark"  # without frames the mission has nothing to log
    report = {**summarize(path), **report}
    far = max(float(np.linalg.norm(r["pos"][:2])) for r in rows)
    checks = {
        "ended_by_the_gate": ("no camera frames" if dark else "pose interrupted too long") in why,
        "held_first": dark or sum(r["holding"] for r in rows) > 10,
        "landed": report["landed"],
        "no_gps": not report["fused_gps"],
        "short_of_goal": 0.7 < far < 1.8,
    }
    report.update(
        outcome="landed early" if checks["ended_by_the_gate"] else "other",
        why=why,
        accepted=all(checks.values()),
        checks={k: bool(v) for k, v in checks.items()},
        max_from_home_m=far,
    )
    return report


def evaluate(path):
    scenario = (path / "scenario.txt").read_text()
    report = {"scenario": scenario, "accepted": False, "expected": EXPECTED[scenario]}
    if scenario in ("survey-outage", "survey-dark"):
        return outage(path, report)
    if not (path / "complete.txt").exists() or (path / "aborted.txt").exists():
        report.update(outcome="incomplete")
        return report
    report = {**summarize(path), **report}
    rows = records(path / "mission.jsonl")
    if not rows:
        raise ValueError("no mission samples")
    log = ULog(
        str(next(path.rglob("*.ulg"))), message_name_filter_list=["vehicle_local_position_groundtruth"]
    )
    p = log.get_dataset("vehicle_local_position_groundtruth").data
    tt = p["timestamp"].astype(float) * 1000
    times = np.array([r["n"] for r in rows])
    if not (tt[0] <= times[0] < times[-1] <= tt[-1] and (np.diff(times) > 0).all()):
        raise ValueError("incomplete simulator truth coverage")
    xy = np.column_stack([np.interp(times, tt, p[axis]) for axis in ("y", "x")])
    distances = np.linalg.norm(xy, axis=1)
    target = np.array(
        validate_request(json.loads((path / "input-plan.json").read_text()))
        if scenario == "survey-plan"
        else TARGETS[scenario]
    )
    close = [float(np.linalg.norm(xy - t, axis=1).min()) for t in target]
    history = []
    for row, point in zip(rows, xy):
        row["truth"] = point.tolist()
        if not history or history[-1][1] != row["phase"] or history[-1][2] != row["target"]:
            history.append([round(row["t"], 3), row["phase"], row["target"]])
    (path / "scored-mission.json").write_text(json.dumps(rows))
    last = rows[-1]
    result = last["reason"] if last["phase"] == "stop" else last["phase"]
    movement = float(np.linalg.norm(np.diff(xy, axis=0), axis=1).sum())
    clearance = min(
        float(np.linalg.norm(xy - np.clip(xy, [a, b], [c, d]), axis=1).min())
        for a, b, c, d in survey_walls(scenario)
    )
    end = float(np.hypot(p["x"][-1], p["y"][-1]))
    coverage = np.array(json.loads((path / "survey.json").read_text())["grid"])
    held = np.array([r["phase"] == "stop" for r in rows])
    excursion = float(np.linalg.norm(xy[held] - xy[held][0], axis=1).max()) if held.any() else 0.0
    checks = {
        "completed": result == EXPECTED[scenario],
        "vision": report["fused_vision"],
        "no_gps": not report["fused_gps"],
        "offboard": report["offboard"],
        "landed": report["landed"],
        "no_failsafe": not report["failsafe"],
        "wall_center_clearance": clearance > 0.6,
        "poses": report["peak_m"] < 0.25,
        "observed": int((coverage == 1).sum()) > 0,
        "stopping": excursion < 0.55,
    }
    paused = np.array([r.get("holding", False) for r in rows])
    edges = np.flatnonzero(np.diff(paused.astype(int), prepend=0) == 1)
    drift = 0.0
    for i in edges:
        j = i + int(np.argmin(np.append(paused[i:], False)))
        drift = max(drift, float(np.linalg.norm(xy[i:j] - xy[i], axis=1).max()))
    report.update(pose_holds=len(edges), hold_drift_m=drift)
    if scenario == "survey-stall":
        checks.update(two_holds=len(edges) == 2, stayed_put=drift < 0.35)
    if scenario in ("survey-loop", "survey-plan", "survey-stall"):
        checks.update(
            all_points=max(close) < 0.25,
            returned=distances[-1] < 0.25 and end < 0.3,
            retraced=any(r["phase"] == "return" for r in rows),
        )
    if scenario in ("survey-wall", "survey-unknown"):
        checks.update(
            stayed_home=distances.max() < 0.25 and all(r["phase"] not in ("out", "return") for r in rows)
        )
    if scenario == "survey-change":
        actors = records(path / "actors.jsonl")
        seen = [r["n"] for r in actors if abs(r["walker"][0] - 1.05) < 0.03]
        checks.update(
            reached_end=max(close) < 0.25,
            obstacle_arrived=bool(seen) and min(seen) < times[-1],
            refused_return=not any(r["phase"] == "return" for r in rows) and distances[-1] > 2.2,
        )
    if scenario == "survey-stale":
        injected = max(abs(r["n"] - r.get("consumer_ts", r["ts"])) for r in rows) / 1e6
        report.update(injected_peak_ms=injected)
        checks.update(
            started=distances.max() > 0.7, short_of_goal=distances.max() < 1.8, injection=injected > 180
        )
    report.update(
        outcome=result,
        accepted=all(checks.values()),
        checks={k: bool(v) for k, v in checks.items()},
        events=history,
        observed_clear=int((coverage == 1).sum()),
        occupied=int((coverage == 2).sum()),
        duration_s=last["t"],
        max_from_home_m=float(distances.max()),
        end_from_home_m=float(distances[-1]),
        after_land_m=end,
        travel_m=movement,
        waypoint_min_errors_m=close,
        nearest_static_wall_m=clearance,
        stop_excursion_m=excursion,
        peak_frame_pose_gap_ms=max(abs(r["n"] - r["ts"]) / 1e6 for r in rows),
    )
    return report


if __name__ == "__main__":
    failed = False
    for item in sys.argv[1:]:
        root = Path(item)
        report = evaluate(root)
        (root / "mission-result.json").write_text(json.dumps(report, indent=2) + "\n")
        print(
            root.name,
            report["outcome"],
            report["accepted"],
            [k for k, v in report.get("checks", {}).items() if not v],
        )
        failed |= not report["accepted"]
    sys.exit(int(failed))
