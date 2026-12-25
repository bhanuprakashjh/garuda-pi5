"""In-memory fast exits, finite yaw search, explicit simulated approval and walking follow."""

import argparse
import json
import math
from collections import deque

import numpy as np

from demo import RIG, BoothYaw, OnboardFollower, sample, wrap
from evidence import Selection
from search import RATE, Search
from trail import Poses, Trail

FOV = math.atan(0.8)
SCENES = (
    "stop",
    "walk",
    "outward",
    "escape",
    "absent",
    "crowd",
    "inherited",
    "twin",
    "unscored",
    "decline",
    "pose_loss",
    "swap",
    "crossing",
)


def trial(
    scene="walk",
    *,
    side=1,
    enabled=True,
    speed=1.25,
    seed=25,
    delay_ticks=6,
    arc_deg=90,
    arc_seconds=4.8,
    trace=None,
):
    """The scene alone knows who is who. Only a simulated click can approve a proposal."""
    if scene not in SCENES or side not in (-1, 1) or not 0 < delay_ticks <= 12:
        raise ValueError("unknown scenario or timing")
    rng = np.random.default_rng(seed)
    bridge = BoothYaw(yaw_limit_deg=None, max_yaw_rate=RATE)
    tracker = OnboardFollower()
    path = Trail()
    queued = deque()
    heading = last_offset = 0.0
    position = np.zeros(2)
    rate = 0.0
    goal = None
    search = None
    events = {}
    identity = Selection()
    gate = Selection()
    last_pose = None
    travel, lost_motion, peak_rate = 0.0, 0.0, 0.0
    locked = 7
    reference = None
    diverted = False
    crossed_edge = False
    swept = 0.0
    false_proposal = False
    later_id = 19
    choice_time = None
    final_gap = None
    missed = 0
    frame = 0
    hold_tick = None
    for tick in range(60 * 26):
        t = tick / 60
        # An arc of radius 3 m followed by a stop or a walk straight outwards.
        # Target motion is identical for passive and active runs.
        angle = side * speed / 3 * (t if scene == "escape" else min(t, arc_seconds))
        distance = 3.0
        if scene in ("walk", "outward"):
            start = 17.0 if scene == "walk" else arc_seconds
            distance += min(5.0, max(0.0, t - start))
        person = distance * np.array([math.cos(angle), -math.sin(angle)])
        final_gap = float(np.linalg.norm(person - position))
        if hold_tick is None and tick % 4 == 0:
            stamp = 1_000_000_000 + round(t * 1e9)
            offset = wrap(math.atan2(position[1] - person[1], person[0] - position[0]) - heading)
            on_screen = abs(offset) < FOV
            crossed_edge |= not on_screen
            candidates = []
            if on_screen and not (crossed_edge and scene in ("absent", "inherited", "twin")):
                tid = later_id if crossed_edge else 7
                candidates.append({"id": tid, "offset": offset, "emb": [1.0, rng.normal(0, 0.035)]})
            if crossed_edge and scene in ("inherited", "twin") and on_screen:
                # A distractor inherits the original track. "twin" has the same vector.
                candidates.append(
                    {"id": 7, "offset": offset, "emb": [1.0, 0.0] if scene == "twin" else [0.0, 1.0]}
                )
            if crossed_edge and scene in ("crowd", "unscored") and candidates:
                candidates.append(
                    {"id": 33, "offset": -0.1, "emb": None if scene == "unscored" else [1.0, 0.01]}
                )
            # Test a direct ID handoff or crossing while tracking off centre,
            # without an intervening empty frame.
            if on_screen and t >= 1.0 and scene == "swap":
                candidates = [{"id": 7, "offset": offset, "emb": [0.0, 1.0]}]
            if on_screen and t >= 1.0 and scene == "crossing":
                candidates.append({"id": 33, "offset": offset + 0.01, "emb": [0.0, 1.0]})
            # Occasional missed detections during reacquisition break the streak.
            if (
                crossed_edge
                and candidates
                and search is not None
                and search.state in ("verify", "sweep")
                and rng.random() < 0.08
            ):
                candidates = []
                missed += 1
            pose = {
                "t_ns": stamp,
                "p": [*position, 0.0],
                "q": [0, 0, -math.sin(heading / 2), math.cos(heading / 2)],
                "delay_ms": 400 if scene == "pose_loss" and crossed_edge else 54,
            }
            if last_pose is None:
                last_pose = dict(pose, t_ns=stamp - 66_666_667)
            queued.append(
                (
                    tick + delay_ticks,
                    frame,
                    position.copy(),
                    heading,
                    person,
                    candidates,
                    last_pose,
                    pose,
                )
            )
            last_pose = pose
            frame += 1
        if queued and queued[0][0] <= tick:
            _, i, xy, yaw, walker, seen, prev, state = queued.popleft()
            poses = Poses([prev, state])
            decision = 1_000_000_000 + round(t * 1e9)
            try:
                poses.at(state["t_ns"], decision)
                healthy = True
            except ValueError:
                healthy = False
            subject = next((p for p in seen if p["id"] == locked), None)
            if search is None and (not healthy or subject is None):
                if "lost" in events:
                    events["second_loss"] = round(t, 3)
                    goal, rate = None, 0.0
                    break
                events["lost"] = round(t, 3)
                search = Search(
                    t, heading, last_offset, reference, enabled=enabled, arc=math.radians(arc_deg)
                )
                goal, rate = None, 0.0
                tracker.reset()
                path.clear()
            if search is not None:
                # Scripted operator input is a separate event, never an automatic approval.
                click = None
                if (
                    choice_time is not None
                    and t - choice_time >= 0.5
                    and scene in ("stop", "walk", "outward")
                ):
                    click = later_id
                rate = search.step(t, heading, seen, accept=click, healthy=healthy)
                events.setdefault(search.state, round(t, 3))
                swept = search.travel
                if search.state == "pause":
                    choice_time = None
                if search.state == "ask" and choice_time is None:
                    choice_time = t
                    false_proposal = search.proposal != later_id
                if search.state == "hold":
                    events["reason"] = search.reason
                    hold_tick = tick
                    queued.clear()
                if search.state == "recovered":
                    locked = search.approved
                    identity = Selection()
                    diverted = locked != later_id
                    search = None
                    tracker.reset()
                    gate = Selection()
                # Translation stays inhibited until the next confirmed, centered frame.
                goal = None
            elif subject is not None:
                # Check every track before steering, including off-centre frames.
                # Clearing a geometric trail must never reset the appearance anchor.
                tracks = [
                    {
                        "id": p["id"],
                        "label": "person",
                        "conf": 0.95,
                        "coasting": False,
                        "box": [600 + 800 * math.tan(p["offset"]), 200, 80, 320],
                    }
                    for p in seen
                ]
                current = {
                    "seq": i,
                    "t": t,
                    "lock": locked,
                    "pinned": True,
                    "tracks": tracks,
                    "emb": {str(p["id"]): p["emb"] for p in seen},
                }
                verdict = identity.check(current, locked if identity.anchor is None else None)
                if verdict != "confirmed":
                    search = Search(t, heading, last_offset, reference, enabled=False)
                    rate, goal = search.stop(verdict), None
                    events.update(hold=round(t, 3), reason=verdict)
                    hold_tick = tick
                    queued.clear()
                    path.clear()
                else:
                    last_offset = subject["offset"]
                    if reference is None:
                        reference = subject["emb"]
                    u = 640 + 800 * math.tan(last_offset)
                    box = {
                        "id": locked,
                        "x": u - 40,
                        "y": 200,
                        "w": 80,
                        "h": 320,
                        "conf": 0.95,
                        "coasting": False,
                    }
                    rate = tracker.step(
                        {
                            "frame_w": 1280,
                            "frame_h": 720,
                            "age_ms": 1000 * delay_ticks / 60,
                            "target": box,
                            "identity": True,
                            "range_source": "none",
                        },
                        t,
                    )["yaw_rate"]
                    if abs(last_offset) > math.radians(7):
                        goal = None
                        path.clear()
                    else:
                        # Only the centered walk assumes a known clear starting corridor.
                        _, obs = sample(
                            i,
                            xy,
                            yaw=-yaw,
                            walker=walker,
                            gate=gate,
                            tid=locked,
                            select=path.previous is None,
                            appearance=subject["emb"],
                        )
                        obs.update(t_ns=state["t_ns"], decision_ns=decision)
                        obs["stereo"]["z_m"] += rng.uniform(-0.025, 0.025)
                        reason, point, goal = path.update(obs, poses, RIG)
                        if point is None or reason == "folded path":
                            goal, rate = None, 0.0
                            events["reason"] = reason
                            break
        if tick % 3 == 0:
            if trace is not None:
                trace.append(
                    [
                        round(t, 3),
                        *map(float, position),
                        float(heading),
                        *map(float, person),
                        search.state if search is not None else "follow",
                    ]
                )
            vehicle = {
                "offboard": True,
                "armed": True,
                "x": 0.0,
                "y": 0.0,
                "z": -1.0,
                "yaw": wrap(heading),
            }
            out = bridge.step(t, vehicle, {"yaw_rate": rate})
            peak_rate = max(peak_rate, abs(out["yaw_rate"]))
            delta_yaw = np.clip(3 * wrap(out["yaw"] - heading), -0.7, 0.7) / 20
            heading += delta_yaw
            if hold_tick is not None:
                swept += abs(delta_yaw)
                if tick - hold_tick >= 120:
                    break
            if goal is not None:
                delta = goal - position
                # A stationary torso with depth noise must not cause repeated corrections.
                length = float(np.linalg.norm(delta))
                move = delta * min(1.0, 1.35 / 20 / length) if length > 0.06 else np.zeros(2)
                position += move
                travel += float(np.linalg.norm(move))
                if search is not None:
                    lost_motion += float(np.linalg.norm(move))
    if trace is not None:
        trace.append(
            [
                round(t, 3),
                *map(float, position),
                float(heading),
                *map(float, person),
                "hold" if "hold" in events else "follow",
            ]
        )
    return {
        "scene": scene,
        "events": events,
        "side": side,
        "search": enabled,
        "wrong_lock": diverted,
        "seed": seed,
        "arc_deg": arc_deg,
        "arc_seconds": arc_seconds,
        "delay_ms": round(delay_ticks * 1000 / 60, 1),
        "speed": speed,
        "missed": missed,
        "wrong_proposal": false_proposal,
        "search_travel_deg": round(math.degrees(swept), 2),
        "translated_while_lost_m": lost_motion,
        "walked_m": round(travel, 3),
        "final_gap_m": round(final_gap, 3),
        "peak_setpoint_rad_s": round(peak_rate, 4),
    }


def benchmark():
    """Paired scenarios. The hold baseline may re-identify anyone who re-enters view."""
    rows = []
    for speed in (1.1, 1.2, 1.3, 1.4, 1.5):
        for side in (-1, 1):
            for delay in (5, 6, 8):
                for name in ("stop", "walk", "outward"):
                    seed = 1000 + 2 * (len(rows) // 3)
                    for arc in (0, 65, 90):
                        rows.append(
                            trial(
                                name,
                                side=side,
                                speed=speed,
                                delay_ticks=delay,
                                seed=seed,
                                enabled=bool(arc),
                                arc_deg=arc or 65,
                            )
                        )
    negatives = [
        trial(name, side=side, seed=2000 + i) for i, name in enumerate(SCENES[3:]) for side in (-1, 1)
    ]
    report = {}
    for arc in (0, 65, 90):
        runs = [r for r in rows if (r["arc_deg"] if r["search"] else 0) == arc]
        losses = [r for r in runs if "lost" in r["events"]]
        resumed = [r for r in losses if "recovered" in r["events"]]
        times = [r["events"]["ask"] - r["events"]["lost"] for r in losses if "ask" in r["events"]]
        report[f"sweep_{arc}" if arc else "passive"] = {
            "trials": len(runs),
            "losses": len(losses),
            "proposed": sum("ask" in r["events"] for r in losses),
            "resumed": len(resumed),
            "median_s_to_proposal": round(float(np.median(times)), 2) if times else None,
            "settled": sum(
                abs(r["final_gap_m"] - 3) < 0.15
                and "reason" not in r["events"]
                and "second_loss" not in r["events"]
                for r in resumed
            ),
        }
    report["negative_cases"] = {
        "trials": len(negatives),
        "holds": sum("hold" in r["events"] for r in negatives),
        "incorrect_suggestions": sum(r["wrong_proposal"] for r in negatives),
        "resumed": sum("recovered" in r["events"] for r in negatives),
    }
    # Vary arc duration independently of speed, after choosing the sweep on the fixed set.
    rng = np.random.default_rng(913)
    varied = []
    for i in range(40):
        params = {
            "scene": "outward",
            "side": (-1) ** i,
            "seed": 9000 + i,
            "delay_ticks": int(rng.integers(5, 10)),
            "speed": round(float(rng.uniform(1.05, 1.7)), 3),
            "arc_seconds": round(float(rng.uniform(4, 6)), 3),
        }
        for active in (False, True):
            varied.append(trial(**params, enabled=active))
    for active in (False, True):
        group = [r for r in varied if r["search"] == active]
        lost = [r for r in group if "lost" in r["events"]]
        report["varied_search" if active else "varied_passive"] = {
            "trials": len(group),
            "losses": len(lost),
            "resumed": sum("recovered" in r["events"] for r in lost),
            "settled": sum(
                "recovered" in r["events"]
                and abs(r["final_gap_m"] - 3) < 0.15
                and not r["events"].get("reason")
                and "second_loss" not in r["events"]
                for r in lost
            ),
        }
    all_rows = rows + negatives + varied
    report["max_travel_while_lost_m"] = max(r["translated_while_lost_m"] for r in all_rows)
    report["max_search_yaw_deg"] = max(r["search_travel_deg"] for r in all_rows)
    return report, all_rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", metavar="NEW_JSON")
    args = parser.parse_args()
    if args.benchmark:
        report, rows = benchmark()
        with open(args.benchmark, "x") as stream:
            json.dump({"report": report, "rows": rows}, stream, indent=2)
        print(json.dumps(report, indent=2))
    else:
        for name in SCENES:
            print(json.dumps(trial(name)))
