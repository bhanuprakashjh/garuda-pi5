"""Exercise the upstream booth controller and UDP transport on the private SITL port."""

import hashlib
import importlib
import json
import math
import sys
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from follow import observe
from room import HEIGHT, WIDTH
from scenario import choreography
from speeds import CASES

LOCAL = "127.0.0.1"
SOURCE = {
    "booth/booth_yaw_bridge.py": "bdd100c26e10bcbbf4ea893f71b26a7e491595dffa7ea0b5354ff2bc6cb67b37",
    "services/garuda-follow/live_onboard.py": "6fbabaf87ed040b062ab3ae15d58a5e9402567e6ccf7571c469e854c561e87d8",
    "services/garuda-follow/onboard_source.py": "106785fbd6b09573cdd54623f1be83c3b96bf143a4ef6988a7bd6f3f8e27a139",
    "services/garuda-follow/onboard_command.py": "1a2f46fa89af617f5f18666f4e2bff304c2f6d0a94ca856a901d1dc6cacfdba7",
}


def upstream(root):
    for file, digest in SOURCE.items():
        if hashlib.sha256((root / file).read_bytes()).hexdigest() != digest:
            raise ValueError("Expected unmodified dd504a0: " + file)
    sys.path[:0] = [str(root / "booth"), str(root / "services/garuda-follow")]
    modules = [importlib.import_module(Path(file).stem) for file in SOURCE]
    for m, file in zip(modules, SOURCE):
        if Path(m.__file__).resolve() != (root / file).resolve():
            raise ValueError("wrong module: " + file)
    return modules[0], modules[1], modules[3]


def snapshot(follower, n, people):
    """Camera surrogate. Only simulated red jersey boxes are selected."""
    selected = [p for p in people if p["kind"] == 0]
    target = None
    if len(selected) == 1:
        x, y, w, h = selected[0]["box"]
        target = dict(id=1, label="person", x=x, y=y, w=w, h=h, conf=0.9, coasting=False)
    obs = dict(
        target=target, frame_w=WIDTH, frame_h=HEIGHT, age_ms=0.0, identity=None, range_source="none"
    )
    cmd = follower.step(obs, n * 1e-9)
    cmd.update(instance="gz", frame_seq=n, frame_epoch="test", transmit=False)
    return dict(
        frame=dict(seq=n, epoch="test"),
        onboard=cmd,
        stats=dict(
            instance="gz", capabilities=dict(mount="vehicle", camera="oak", distance_source="none")
        ),
        tracks=[target] if target else [],
        lock=dict(id=1, coasting=False),
    )


def trial(vio, move, px, link, port, scenario, modules):
    bridge, live, onboard = modules
    case = CASES[scenario]
    ctl = bridge.BoothYaw(yaw_limit_deg=None, max_yaw_rate=case.yaw_cap)
    follower = onboard.OnboardFollower()
    if link.sock.getsockname()[0] != LOCAL:
        raise ValueError("loopback required")
    Path("stereo").mkdir()
    start = vio.tick + 3_000_000_000
    next_tick = vio.tick
    last_frame = last_tick = 0
    pending = deque()
    latest = None
    switched = False
    deadline = time.monotonic() + case.seconds * 4 + 20
    out = None
    with (
        open("trial.jsonl", "w", buffering=1) as frames,
        open("bridge.jsonl", "w", buffering=1) as ticks,
    ):
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("bridge trial")
            now = vio.tick
            if now >= next_tick:
                seconds = now * 1e-9
                t = (now - start) * 1e-9
                if last_tick and (now - last_tick) * 1e-9 > bridge.LOOP_STALL_S:
                    raise RuntimeError("bridge loop stall")
                last_tick = now
                next_tick += round(1e9 / bridge.RATE_HZ)
                if next_tick <= now:
                    next_tick = now + round(1e9 / bridge.RATE_HZ)
                link.poll(seconds)
                if link.st.address not in (None, (LOCAL, port)):
                    raise RuntimeError("unexpected simulator source")
                view = link.view(seconds)
                while pending and now - pending[0][0] >= 100_000_000:
                    latest = pending.popleft()
                cmd = None
                age = None
                reason = "no frame"
                if latest:
                    age = (now - latest[0]) * 1e-6
                    cmd, reason = live.validate(latest[1], age, age)
                out = ctl.step(seconds, view, cmd, link.st.pop_event())
                if out["send"]:
                    link.send(out, seconds)
                ticks.write(
                    json.dumps(
                        dict(t=t, fc=view, age=age, cmd=cmd and cmd["yaw_rate"], reason=reason, out=out)
                    )
                    + "\n"
                )
                if t >= -1.5 and not switched:
                    if not view or not view["armed"]:
                        raise RuntimeError(("missing SITL telemetry", vars(link.st)))
                    px("commander mode offboard")
                    switched = True
                if t >= 0 and out["state"] != "TRACK":
                    raise RuntimeError(("bridge not tracking", out, view))
            n, images = vio.frame
            if n == last_frame:
                time.sleep(0.001)
                continue
            last_frame = n
            t = (n - start) * 1e-9
            ts, pos, yaw = vio.latest
            if abs(n - ts) > 180000000 or not 1.0 < pos[2] < 1.72:
                raise ValueError(("invalid pose", t, n - ts, pos))
            people = observe(images)
            pending.append((n, snapshot(follower, n, people)))
            actor, other = choreography(scenario, t)
            if t >= 0:
                move("walker", actor)
            if not cv2.imwrite(
                f"stereo/{n}.png", np.hstack(images)[:, :, ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1]
            ):
                raise OSError("stereo write")
            visible = any(p["kind"] == 0 for p in people)
            row = dict(
                t=t,
                n=n,
                ts=ts,
                pos=pos.tolist(),
                yaw=yaw,
                people=people,
                actor=actor,
                other=other,
                cmd=[out["y"], out["x"], math.pi / 2 - out["yaw"]],
                mode="follow" if visible else "wait",
                reason="",
                approve=False,
                gap=None,
            )
            frames.write(json.dumps(row) + "\n")
            if t >= case.seconds:
                break
