"""Run a recorded scenario on the private simulator instance only."""

import json
import math
import time
from pathlib import Path

import cv2
import numpy as np
from pymavlink.dialects.v20 import common as mav

from follow import Follow, observe
from scenario import choreography
from speeds import CASES


def exercise(vio, move, px, rx, port, scenario, system=44):
    if rx.getsockname()[0] != "127.0.0.1":
        raise ValueError("expected local simulator")
    encoder = mav.MAVLink(None, srcSystem=245, srcComponent=191)
    case = CASES.get(scenario)
    c = Follow(scenario != "passive" and (not case or case.policy != "yaw"), case=case)
    start = vio.tick * 1.0e-9 + 2.2
    last = 0
    duration = (
        case.seconds
        if case
        else {
            "combined": 37,
            "pair": 11,
            "masked": 26,
            "walk": 12,
            "cross": 11,
            "barrier": 23,
            "search": 26,
            "passive": 26,
            "twin": 25,
            "missing": 26,
        }[scenario]
    )
    active = False
    deadline = time.monotonic() + duration * 3 + 15
    Path("stereo").mkdir()
    old = ""
    route = None
    if scenario in ("barrier", "combined"):
        from mapping import StereoMap

        mapping = StereoMap()
        waypoint = 0
        c.command[:2] = vio.latest[1][:2]
    with open("trial.jsonl", "w", buffering=1) as report:
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("scenario")
            n, images = vio.frame
            if n == last:
                time.sleep(0.002)
                continue
            last = n
            t = n * 1e-9 - start
            ts, pos, yaw = vio.latest
            if abs(n - ts) > 180000000 or not 1.0 < pos[2] < 1.72:
                raise ValueError(("invalid pose", t, n - ts, pos))
            people = observe(images)
            actor, other = choreography(scenario, t)
            if t >= 0:
                move("walker", actor)
                if scenario in ("cross", "twin", "pair"):
                    move("other", other)
            approve = (
                c.ask is not None and t - c.ask > 0.55 and scenario in ("search", "masked", "combined")
            )
            before = c.command.copy()
            c.update(t, pos, yaw, people, click=approve)
            if case and case.policy == "yaw":
                c.command[:2] = 0.0
            if scenario in ("barrier", "combined"):
                if route is None:
                    c.command[:2] = before[:2]
                    mapping.project(images, people, vio.state)
                    if mapping.frames >= 10:
                        route = mapping.detour()
                        print("detour", route, mapping.points().shape)
                        np.savetxt("survey.csv", mapping.points(), delimiter=",")
                        Path("waypoints.json").write_text(json.dumps(route))
                        if not route:
                            c.hold("no observed detour")
                elif waypoint < len(route) and c.mode == "follow":
                    c.mode = "bypass"
                    delta = np.array(route[waypoint]) - before[:2]
                    c.command[:2] = before[:2] + delta * min(
                        1.0, 0.043 / max(0.001, np.linalg.norm(delta))
                    )
                    if np.linalg.norm(c.command[:2] - pos[:2]) > 0.55:
                        c.command[:2] = before[:2]
                    if np.linalg.norm(np.array(route[waypoint]) - pos[:2]) < 0.20:
                        waypoint += 1
                elif c.mode == "hold":
                    c.command[:2] = before[:2]
            if scenario == "combined" and c.mode == "follow" and c.gap is not None:
                # Cap the remaining setpoint lead by the observed excess gap.
                short = c.command[:2] - pos[:2]
                limit = max(0.0, c.gap - 3.0)
                c.command[:2] = pos[:2] + short * min(1.0, limit / max(0.001, np.linalg.norm(short)))
            if c.mode != old:
                print(round(t, 2), c.mode, c.reason, pos, round(yaw, 3), flush=True)
                old = c.mode
            x, y, a = c.command
            packet = encoder.set_position_target_local_ned_encode(
                int(n // 10**6),
                system,
                1,
                mav.MAV_FRAME_LOCAL_NED,
                0x9F8,
                y,
                x,
                -1.35,
                0,
                0,
                0,
                0,
                0,
                0,
                math.pi / 2 - a,
                0,
            )
            rx.sendto(packet.pack(encoder), ("127.0.0.1", port))
            encoder.seq = (encoder.seq + 1) % 256
            if not active and t >= -1.0:
                px("commander mode offboard")
                active = True
            if not cv2.imwrite(
                f"stereo/{n}.png", np.hstack(images)[:, :, ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1]
            ):
                raise OSError("stereo write")
            report.write(
                json.dumps(
                    {
                        "t": t,
                        "n": n,
                        "ts": ts,
                        "pos": pos.tolist(),
                        "yaw": yaw,
                        "cmd": c.command.tolist(),
                        "people": people,
                        "mode": c.mode,
                        "reason": c.reason,
                        "gap": c.gap,
                        "approve": approve,
                        "actor": actor,
                        "other": other,
                    }
                )
                + "\n"
            )
            if t >= duration:
                break
