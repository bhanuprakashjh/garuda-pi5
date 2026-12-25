"""Validate the upstream booth traces, including a replay against the guarded controller."""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from pyulog import ULog

from room import WIDTH
from speed_score import measures
from speeds import CASES

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "booth"))
from booth_yaw_bridge import BoothYaw, wrap


def booth_measures(path):
    results = measures(path)
    case = CASES[(path / "scenario.txt").read_text().strip()]
    assert case.policy == "booth"
    ticks = [json.loads(row) for row in (path / "bridge.jsonl").read_text().splitlines()]
    replay = BoothYaw(yaw_limit_deg=None, max_yaw_rate=case.yaw_cap)
    for tick in ticks:
        command = None if tick["cmd"] is None else dict(yaw_rate=tick["cmd"])
        out = replay.step(tick["t"], tick["fc"], command)
        actual = tick["out"]
        assert actual["state"] == out["state"] and actual["send"] == out["send"]
        assert abs(wrap(actual["yaw"] - out["yaw"])) < 1e-6
        for k in ("x", "y", "z", "yaw_rate"):
            assert abs(actual[k] - out[k]) < 1e-6
    active = [tick for tick in ticks if tick["t"] >= 0]
    assert all(r["out"]["state"] == "TRACK" and r["out"]["send"] for r in active)
    assert len({tuple(r["out"][k] for k in ("x", "y", "z")) for r in active}) == 1
    sent = max(abs(r["out"]["yaw_rate"]) for r in active)
    assert sent <= case.yaw_cap + 1e-6
    rows = json.loads((path / "scored.json").read_text())
    start = rows[0]["n"] * 1e-9 - rows[0]["t"]
    log = ULog(str(next(path.rglob("*.ulg"))), message_name_filter_list=["vehicle_attitude_groundtruth"])
    att = log.get_dataset("vehicle_attitude_groundtruth").data
    t = att["timestamp"] * 1e-6 - start
    w, x, y, z = (att[f"q[{i}]"].astype(float) for i in range(4))
    heading = np.degrees(np.unwrap(np.pi / 2 - np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))))
    stop = 7.2 / case.speed
    after = (t >= stop) & (t <= case.seconds)
    # Compare yaw after the stop with the final heading, independently of camera detection.
    yaw = heading[after]
    end = float(np.median(yaw[-20:]))
    outside = t[after][np.abs(yaw - end) > 2]
    tail = heading[(t >= stop + 3) & (t <= case.seconds)]
    results.update(
        edge_frames=sum(
            any(
                p["kind"] == 0 and (p["box"][0] <= 0 or p["box"][0] + p["box"][2] >= WIDTH)
                for p in row["people"]
            )
            for row in rows
            if row["t"] >= 0
        ),
        peak_cmd_rad_s=max(abs(r["cmd"] or 0) for r in active),
        peak_sent_rad_s=sent,
        n_ticks=len(active),
        max_age_ms=max(r["age"] for r in active),
        max_tick_ms=1000 * np.diff([r["t"] for r in active]).max(),
        span_after_3s_deg=np.ptp(tail),
        overshoot_deg=max(0.0, yaw.max() - end),
        last_outside_2deg_s=outside[-1] - stop if outside.size else 0.0,
        replayed_ticks=len(ticks),
    )
    return results


if __name__ == "__main__":
    writer = None
    for arg in sys.argv[1:]:
        data = booth_measures(Path(arg))
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=list(data), lineterminator="\n")
            writer.writeheader()
        writer.writerow(
            {
                k: round(float(v), 4) if isinstance(v, (float, np.floating)) else v
                for k, v in data.items()
            }
        )
