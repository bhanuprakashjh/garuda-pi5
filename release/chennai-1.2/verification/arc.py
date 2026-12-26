"""Controller-only circular walk. Case parameters and Camera come from the simulation.
The vehicle response is the first-order approximation from demo.circle. No sockets."""

from pathlib import Path
import sys
import math
import statistics
import random
import json
from collections import deque

src = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(src / p)
    for p in (
        "bench/follow_vio/gazebo",
        "bench/follow_vio",
        "bench",
        "booth",
        "services/garuda-follow",
        "hosts/pi5",
    )
]
from booth_trial import Camera
from booth_yaw_bridge import BoothYaw, wrap
from speeds import Case
from live_onboard import validate
from onboard_command import OnboardFollower


def run(speed, cap, seed, miss, late):
    camera = Camera(OnboardFollower(), Case("booth", cap, speed, "arc", 15.0, "checkout", miss, late))
    camera.rng = random.Random(seed)
    policy = BoothYaw(yaw_limit_deg=None, max_yaw_rate=cap)
    q = deque()
    next_frame = -1024
    last = None
    peak = yaw = 0.0
    for now in range(-1000, 15001, 50):
        delta = speed / 3 * (max(0, now) / 1000) - yaw
        peak = max(peak, abs(math.degrees(delta)))
        if abs(delta) >= math.atan(0.8):
            return now / 1000, peak
        while next_frame <= now:
            u = 320 + 400 * math.tan(delta)
            msg = camera.frame(
                (next_frame + 3000) * 10**6, next_frame / 1000, [dict(kind=0, box=[u - 20, 100, 40, 160])]
            )
            if msg is not None:
                q.append(msg)
            next_frame += 64
        ns = (now + 3000) * 10**6
        while q and q[0][0] <= ns:
            last = q.popleft()
        cmd = None
        if last:
            t, s = last
            cmd, _ = validate(s, (ns - s["frame"]["seq"]) / 1e6, (ns - t) / 1e6)
            assert not cmd or cmd["forward_vel"] == 0
        virtual = dict(armed=True, offboard=True, x=0.0, y=0.0, z=-1.0, yaw=wrap(yaw))
        out = policy.step(now / 1000 + 3, virtual, cmd)
        yaw += max(-0.7, min(0.7, 3 * wrap(out["yaw"] - yaw))) / 20
    return None, peak


for speed, cap in [(0.7, 0.25), (1.2, 0.25), (1.2, 0.40), (1.2, 0.5), (1.5, 0.5)]:
    for late in [0, 0.10]:
        rows = [run(speed, cap, seed, 0.1, late) for seed in range(20)]
        print(
            json.dumps(
                dict(
                    speed=speed,
                    cap=cap,
                    delay_fraction=late,
                    miss_fraction=0.1,
                    runs=len(rows),
                    lost=sum(t is not None for t, _ in rows),
                    median_peak_deg=round(statistics.median(p for _, p in rows), 1),
                )
            ),
            flush=True,
        )
