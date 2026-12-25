"""Evaluate the recorded flight independently using simulator truth from the ULog."""

import json
import sys
from pathlib import Path

import numpy as np
from pyulog import ULog

from room import WALLS


def records(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


def summarize(path):
    flight = ULog(str(next(path.rglob("*.ulg"))))
    data = lambda name: flight.get_dataset(name).data
    truth = data("vehicle_local_position_groundtruth")
    clock = truth["timestamp"].astype(float) * 1000
    ground = np.stack((truth["y"], truth["x"], -truth["z"]), axis=1)

    def sample(t):
        return np.stack([np.interp(t, clock, c) for c in ground.T], axis=1)

    status = data("vehicle_status")
    flags = data("estimator_status_flags")
    states = records(path / "states.jsonl")
    sv = [s for s in states if clock[0] <= s["t_ns"] <= clock[-1]]
    n = np.array([s["t_ns"] for s in sv])
    p = np.array([s["p"] for s in sv])
    xyz = sample(n)
    error = np.linalg.norm((p - p[0]) - (xyz - xyz[0]), axis=1)
    delays = np.array([(s["received_ns"] - s["t_ns"]) * 1e-6 for s in sv])
    result = {
        "px4": flight.msg_info_dict.get("ver_sw"),
        "fused_gps": bool(flags["cs_gnss_pos"].any() or flags["cs_gnss_vel"].any()),
        "fused_vision": bool(flags["cs_ev_pos"].any()),
        "failsafe": bool(status["failsafe"].any()),
        "landed": bool(
            status["arming_state"][-1] == 1
            and status["arming_state"].max() == 2
            and data("vehicle_land_detected")["landed"][-1]
        ),
        "offboard": bool((status["nav_state"] == 14).any()),
        "frames": len(states),
        "compared": len(sv),
        "rms_m": float(np.sqrt(np.mean(error**2))),
        "peak_m": float(error.max()),
        "p95_sim_delay_ms": float(np.percentile(delays, 95)),
        "peak_altitude_m": float(np.max(ground[:, 2]) - xyz[0, 2]),
    }
    if not (path / "trial.jsonl").exists():
        return result
    rows = records(path / "trial.jsonl")
    actors = records(
        path / "original-actors.jsonl"
        if (path / "original-actors.jsonl").exists()
        else path / "actors.jsonl"
    )
    assert actors[0]["n"] <= rows[0]["n"] and actors[-1]["n"] >= rows[-1]["n"], "incomplete actor truth"
    times = np.array([r["n"] for r in rows])
    assert times[-1] <= clock[-1] and times[0] >= clock[0]
    drone = sample(times)
    walker = np.stack(
        [np.interp(times, [a["n"] for a in actors], [a["walker"][i] for a in actors]) for i in (0, 1)],
        axis=1,
    )
    gap = np.linalg.norm(drone[:, :2] - walker, axis=1)
    result.update(
        final_gap_m=float(gap[-1]),
        min_gap_m=float(gap.min()),
        max_gap_m=float(gap.max()),
        travel_m=float(np.linalg.norm(np.diff(drone[:, :2], axis=0), axis=1).sum()),
        final_mode=rows[-1]["mode"],
        reason=rows[-1]["reason"],
        frames_saved=len(rows),
    )
    previous = ""
    events = []
    for i, row in enumerate(rows):
        if previous != row["mode"]:
            previous = row["mode"]
            events.append([round(row["t"], 3), previous])
        row.update(truth=drone[i].tolist(), walker=walker[i].tolist(), actual_gap=float(gap[i]))
    result["events"] = events
    result["end_s"] = rows[-1]["t"]
    result["dual_red_frames"] = sum(sum(p["kind"] == 0 for p in row["people"]) >= 2 for row in rows)
    result["last_gap_error_m"] = float(gap[-1] - 3)
    result["stereo_samples"] = sum(r["gap"] is not None and r["mode"] == "follow" for r in rows)
    if result["stereo_samples"]:
        result["mean_abs_gap_error_m"] = float(
            np.mean(
                [
                    abs(r["gap"] - r["actual_gap"])
                    for r in rows
                    if r["gap"] is not None and r["mode"] == "follow"
                ]
            )
        )
    for idx, r in enumerate(rows):
        if r["mode"] in ("grace", "hold"):
            stop = next(
                (j for j in range(idx + 1, len(rows)) if rows[j]["mode"] == "recovered"), len(rows)
            )
            result["max_hold_excursion_m"] = float(
                np.max(np.linalg.norm(drone[idx:stop, :2] - drone[idx, :2], axis=1))
            )
            result["max_xy_setpoint_delta_m"] = float(
                np.max(
                    np.linalg.norm(
                        np.array([v["cmd"][:2] for v in rows[idx:stop]]) - r["cmd"][:2], axis=1
                    )
                )
            )
            break
    if (path / "waypoints.json").exists():
        center = drone[:, :2]
        result["nearest_barrier_m"] = float(
            np.min(np.linalg.norm(center - np.clip(center, [2.66, -0.55], [3.04, 0.55]), axis=1))
        )
        result["nearest_wall_m"] = min(
            float(np.min(np.linalg.norm(center - np.clip(center, [a, b], [c, d]), axis=1)))
            for a, b, c, d in WALLS
        )
    result["aborted"] = (path / "aborted.txt").exists() or "Traceback" in (
        (path.parent / (path.name + ".log")).read_text()
        if (path.parent / (path.name + ".log")).exists()
        else ""
    )
    if result["aborted"]:
        result["final_mode"] = "aborted"
        result["reason"] = "incomplete scenario, inspect run log"
    result["approval"] = any(r["approve"] for r in rows)
    result["max_gap_between_frames_ms"] = float(np.max(np.diff(times)) / 1e6)
    (path / "scored.json").write_text(json.dumps(rows))
    return result


if __name__ == "__main__":
    for key in sys.argv[1:]:
        path = Path(key)
        result = summarize(path)
        (path / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        print(path.name, {k: round(v, 4) if isinstance(v, float) else v for k, v in result.items()})
