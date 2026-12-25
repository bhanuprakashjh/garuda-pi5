"""Scripted actors. The tracker receives images only."""

import math

from speeds import CASES, trajectory


def choreography(scenario, t):
    t = max(0, t)
    if scenario in CASES:
        return trajectory(CASES[scenario], t), (7.0, -3.0, 0.0)
    x, y, angle = 3.35 + min(t * 0.55, 3.0), 0.0, 0.0
    extra = (7.0, -3.0, 0.0)
    if scenario in ("search", "masked", "passive", "twin", "missing"):
        angle = min(1.62, max(0, t - 9) * 0.48)
        if t > 9:
            r = 3.25 + min(1.8, max(0, t - 18) * 0.5)
            x, y = 3.10 + r * math.cos(angle), r * math.sin(angle)
        if scenario == "missing" and t >= 12.3:
            x, y = 7.0, -3.0
        if scenario == "twin" and t >= 12.3:
            extra = (x - 1.0, y, angle)
    if scenario == "pair":
        extra = (4.4, min(-0.95, -3.0 + max(0, t - 3) * 1.25), 0.0)
    if scenario == "cross":
        extra = (4.15, min(3.0, -3.0 + max(0, t - 3) * 1.25), math.pi / 2)
    if scenario == "barrier":
        x, y, angle = 3.35 + min(t * 0.55, 5.25), 0.0, 0.0
    if scenario == "combined":
        x = min(8.15, 3.35 + 0.55 * t)
        if t >= 19:
            angle = min(1.62, (t - 19) * 0.48)
            r = 3.1 + min(1.8, max(0, t - 28) * 0.5)
            x, y = 5.05 + r * math.cos(angle), r * math.sin(angle)
    return (x, y, angle), extra


def place(node, name, pose):
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.msgs10.pose_pb2 import Pose

    p = Pose(name=name)
    p.position.x, p.position.y, yaw = pose
    p.orientation.z, p.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    ok, res = node.request("/world/default/set_pose", p, Pose, Boolean, 1300)
    if not ok or not res.data:
        raise RuntimeError(("Gazebo actor update failed", ok, res, name, pose))


if __name__ == "__main__":
    import json
    import sys

    from gz.transport13 import Node

    node = Node()
    for line in sys.stdin:
        try:
            place(node, *json.loads(line))
            print("ok", flush=True)
        except RuntimeError as e:
            print(e, flush=True)
