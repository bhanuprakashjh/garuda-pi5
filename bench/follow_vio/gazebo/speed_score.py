"""Compare complete speed trials using Gazebo truth, independently of VIO."""

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
from pyulog import ULog

from speeds import CASES


def measures(path):
    case = CASES[(path / "scenario.txt").read_text().strip()]
    result = json.loads((path / "result.json").read_text())
    if result["aborted"] or not (path / "complete.txt").exists() or result["end_s"] < case.seconds:
        raise ValueError(f"incomplete scenario: {path}")
    rows = json.loads((path / "scored.json").read_text())
    log = ULog(str(next(path.rglob("*.ulg"))))
    data = log.get_dataset("vehicle_local_position_groundtruth").data
    att = log.get_dataset("vehicle_attitude_groundtruth").data
    w, x, y, z = (att[f"q[{i}]"].astype(float) for i in range(4))
    angle = np.unwrap(np.pi / 2 - np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    start = rows[0]["n"] * 1.0e-9 - rows[0]["t"]
    t = data["timestamp"].astype(float) * 1.0e-6 - start
    ta = att["timestamp"].astype(float) * 1.0e-6 - start
    times = np.array([r["t"] for r in rows])
    v = np.hypot(data["vx"], data["vy"])
    active = (t >= 0) & (t <= case.seconds)
    gap = np.array([r["actual_gap"] for r in rows])
    # 200 ms windows to avoid quantization of angular differences.
    u = np.arange(0.0, case.seconds - 0.2, 0.02)
    rate = np.abs(np.degrees(np.interp(u + 0.2, ta, angle) - np.interp(u, ta, angle)) / 0.2)
    delta = np.array([np.subtract(r["walker"], r["truth"][:2]) for r in rows])
    residual = np.arctan2(delta[:, 1], delta[:, 0]) - np.interp(times, ta, angle)
    error = np.abs(np.degrees(np.angle(np.exp(1j * residual))))
    stop = {
        "straight": 4.0,
        "arc": 7.2 / case.speed if case.policy == "booth" else 6.0,
        "corner": 2.5 + (1.5 * math.pi / 2 + 3) / case.speed,
    }[case.path]
    missing = [r["t"] for r in rows if r["t"] >= 0 and not any(p["kind"] == 0 for p in r["people"])]
    return dict(
        run=path.name,
        path=case.path,
        walker_mps=case.speed,
        cap_rad_s=case.yaw_cap,
        peak_mps=v[active].max(),
        last_walking_sec_mps=v[(t >= stop - 1) & (t < stop)].mean(),
        max_gap_m=gap.max(),
        stop_gap_m=np.interp(stop, times, gap),
        min_gap_m=gap.min(),
        end_gap_m=gap[-1],
        peak_yaw_deg_s=rate.max(),
        peak_error_deg=error.max(),
        final_3s_heading_span_deg=np.degrees(
            np.ptp(angle[(ta >= case.seconds - 3) & (ta <= case.seconds)])
        ),
        final_3s_gap_span_m=np.ptp(gap[times >= case.seconds - 3]),
        first_miss_s=missing[0] if missing else "",
        miss_frames=len(missing),
        end_mode=result["final_mode"],
        peak_vio_cm=result["peak_m"] * 100,
        gps=result["fused_gps"],
        vision=result["fused_vision"],
        offboard=result["offboard"],
        failsafe=result["failsafe"],
        landed=result["landed"],
    )


if __name__ == "__main__":
    output = None
    for arg in sys.argv[1:]:
        values = measures(Path(arg))
        if output is None:
            output = csv.DictWriter(sys.stdout, fieldnames=list(values), lineterminator="\n")
            output.writeheader()
        output.writerow(
            {
                k: round(float(v), 3) if isinstance(v, (float, np.floating)) else v
                for k, v in values.items()
            }
        )
