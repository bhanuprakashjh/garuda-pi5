"""Fixed paths in Gazebo. Controller gets only the policy, never the walker trajectory."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    policy: str
    yaw_cap: float
    speed: float = 1.2
    path: str = "straight"
    seconds: float = 12.0
    # Booth trials only. Which bridge code flies, and what goes wrong with the camera:
    code: str = "dd504a0"  # the drone's revision, or "checkout" for this repository
    miss: float = 0.0  # share of frames in which the detector misses the person
    late: float = 0.0  # share of results delivered 150 ms later
    freeze: str = ""  # 1.5 s without frames from t = 3 s, after a "missed" or a "seen" one


CASES = {
    "miss25old": Case("booth", 0.25, 0.7, "arc", 15.0, miss=0.10),
    "miss25": Case("booth", 0.25, 0.7, "arc", 15.0, "checkout", miss=0.10),
    "miss40old": Case("booth", 0.40, 1.2, "arc", 15.0, miss=0.10),
    "miss40": Case("booth", 0.40, 1.2, "arc", 15.0, "checkout", miss=0.10),
    "late40": Case("booth", 0.40, 1.2, "arc", 15.0, "checkout", miss=0.10, late=0.10),
    "frozen40": Case("booth", 0.40, 1.2, "arc", 15.0, "checkout", freeze="missed"),
    "frozenseen40": Case("booth", 0.40, 1.2, "arc", 15.0, "checkout", freeze="seen"),
    "booth25": Case("booth", 0.25, 1.2, "arc", 15.0),
    "booth40": Case("booth", 0.40, 1.2, "arc", 15.0),
    "booth50": Case("booth", 0.50, 1.2, "arc", 15.0),
    "brisk40": Case("booth", 0.40, 1.5, "arc", 15.0),
    "brisk50": Case("booth", 0.50, 1.5, "arc", 15.0),
    "slow": Case("original", 0.25, 0.55),
    "original": Case("original", 0.25),
    "raised": Case("raised", 0.25),
    "buffer": Case("buffer", 0.25),
    "matched": Case("matched", 0.25),
    "arc075": Case("yaw", 0.25, 0.75, "arc", 12.0),
    "arc120": Case("yaw", 0.25, 1.2, "arc", 12.0),
    "arcfast": Case("yaw", 0.5, 1.2, "arc", 12.0),
    "corner25": Case("matched", 0.25, 1.2, "corner", 19.0),
    "yawfix": Case("yawfix", 0.5, 1.2, "corner", 19.0),
    "straight50": Case("damped", 0.5),
    "damped": Case("damped", 0.5, 1.2, "corner", 19.0),
    "damped25": Case("damped", 0.25, 1.2, "corner", 19.0),
    "corner50": Case("matched", 0.5, 1.2, "corner", 19.0),
}


def trajectory(case, t):
    t = max(0.0, t)
    if case.path == "arc":
        # Yaw-only comparison. Hold XYZ while the walker moves around the takeoff point.
        a = (
            min(7.2 / case.speed, t) * case.speed / 3
            if case.policy == "booth"
            else min(6.0, t) * case.speed / 3
        )
        return 3 * math.cos(a), 3 * math.sin(a), a
    if case.path == "corner":
        # Straight walk followed by a continuous quarter-circle into the side aisle.
        straight = min(2.5, t) * case.speed
        a = min(math.pi / 2, max(0, t - 2.5) * case.speed / 1.50)
        side = min(3.0, max(0, (t - 2.5) * case.speed - 1.50 * math.pi / 2))
        return 3.35 + straight + 1.50 * math.sin(a), 1.50 * (1 - math.cos(a)) + side, a
    return 3.35 + min(4.0, t) * case.speed, 0.0, 0.0
