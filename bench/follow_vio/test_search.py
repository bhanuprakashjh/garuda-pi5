"""Synthetic recovery and map checks. No network, camera or external runner."""

import itertools
import math
from collections import Counter

import numpy as np
import pytest

from indoor import plan
from mapped_route import make_trajectory, occupancy
from search import RATE, SWEEP_LIMIT, Search
from search_trial import trial
from synthetic_room import motion, planes, render


@pytest.mark.parametrize("side", [-1, 1])
def test_edge_first_one_reversal_and_hold(side):
    s = Search(0.0, 3.1, side * 0.6, [1.0, 0.0])
    yaw = 3.1
    stages = []
    for i in range(210):
        rate = s.step(i / 15, yaw, [])
        assert abs(rate) <= RATE
        if i < 3:
            assert rate == 0
        if rate:
            stages.append(math.copysign(1, rate))
        yaw += rate / 15
    assert stages[0] == side and stages[-1] == -side
    assert sum(a != b for a, b in itertools.pairwise(stages)) == 1
    assert s.state == "hold" and s.travel <= SWEEP_LIMIT


def test_central_occlusion_does_not_start_sweep():
    s = Search(0.0, 0.0, 0.1, [1.0, 0.0])
    for i in range(190):
        assert s.step(i / 15, 0.0, []) == 0
    assert s.state == "hold" and not s.scanned


def test_proposal_needs_new_approval_and_consistent_fresh_frames():
    s = Search(0.0, 0.0, 0.6, [1.0, 0.0])
    p = {"id": 10, "emb": [1.0, 0.0], "offset": 0.01}
    for i in range(8):
        assert s.step(i / 15, 0.0, [p] if i != 3 else [], accept=10 if i == 1 else None) in (0.0, RATE)
    assert s.proposal is None
    for i in range(8, 14):
        s.step(i / 15, 0.0, [p])
    assert s.state == "ask" and s.approved is None
    s.step(14 / 15, 0.0, [p], accept=11)
    assert s.state == "ask"
    s.step(15 / 15, 0.0, [dict(p, id=11)], accept=10)
    assert s.state == "hold" and s.approved is None


def test_bad_timing_cancels_even_a_valid_sighting():
    s = Search(0.0, 0.0, 0.65, [1.0, 0.0])
    s.step(0.0, 0.0, [])
    assert s.step(0.25, 0.0, [{"id": 7, "emb": [1.0, 0.0], "offset": 0.2}]) == 0
    assert s.state == "hold"


@pytest.mark.parametrize("side", [-1, 1])
@pytest.mark.parametrize("scene", ["stop", "walk", "outward"])
def test_search_recovers_beyond_stationary_view_and_resumes_only_after_click(scene, side):
    passive = trial(scene, side=side, enabled=False)
    assert "recovered" not in passive["events"]
    r = trial(scene, side=side)
    events = r["events"]
    assert events["lost"] < events["sweep"] < events["ask"] < events["center"] < events["recovered"]
    assert r["translated_while_lost_m"] == 0 and not r["wrong_lock"]
    assert abs(r["final_gap_m"] - 3.0) < 0.15 and r["peak_setpoint_rad_s"] <= RATE
    if scene != "stop":
        assert r["walked_m"] > 4.5


@pytest.mark.parametrize(
    "scene", ["escape", "absent", "crowd", "inherited", "twin", "unscored", "decline", "pose_loss"]
)
def test_no_unapproved_relock(scene):
    r = trial(scene)
    assert r["translated_while_lost_m"] == 0 and "hold" in r["events"]
    assert r["search_travel_deg"] <= math.degrees(SWEEP_LIMIT)
    assert "recovered" not in r["events"]
    assert r["wrong_proposal"] == (scene == "twin")


def test_unknown_and_conflicting_map_votes_block_route():
    clear = Counter({(x, y): 3 for x in range(10) for y in range(10)})
    hits = Counter()
    assert plan(occupancy(hits, clear), (2, 4), (7, 4))
    for x in range(10):
        clear[(x, 4)] = 2
    assert not plan(occupancy(hits, clear), (2, 2), (2, 7))
    hits[(2, 2)] = 1
    assert occupancy(hits, clear)[2][2] == "?"
    hits[(2, 2)] = 3
    assert occupancy(hits, clear)[2][2] == "#"


def test_route_motion_and_survey_are_in_metres():
    pose = make_trajectory([(20, 7), (21, 7), (21, 8)])
    np.testing.assert_allclose(pose(0)[0], [0, 1, 0])
    np.testing.assert_allclose(pose(18)[0], [0.25, 1.25, 0])
    np.testing.assert_allclose(motion(18)[0], motion(0)[0], atol=1e-12)
    rng = np.random.default_rng(24)
    scene = list(planes(rng))
    left, right = [render(scene, 0, b, rng) for b in (0, 0.075)]
    # 400 px focal length * .075 m baseline / 2.6 m barrier = 11.54 px.
    errors = [
        np.mean(abs(left[100:300, 290:350].astype(float) - right[100:300, 290 - d : 350 - d]))
        for d in range(20)
    ]
    assert np.argmin(errors) in (11, 12)


def test_gap_revokes_proposal_and_needs_new_approval():
    s = Search(0.0, 0.0, 0.6, [1.0, 0.0])
    p = {"id": 7, "emb": [1.0, 0.0], "offset": 0.05}
    for i in range(7):
        s.step(i / 15, 0.0, [p])
    assert s.state == "ask"
    assert s.step(7 / 15, 0.0, [], accept=7) == 0 and s.proposal is None
    s.step(8 / 15, 0.0, [p], accept=7)
    assert s.state == "verify" and s.approved is None
    for i in range(9, 15):
        s.step(i / 15, 0.0, [p])
    assert s.state == "ask" and s.approved is None
    s.step(1.0, 0.0, [p], accept=7)
    assert s.state == "recovered"


@pytest.mark.parametrize("scene,reason", [("swap", "appearance changed"), ("crossing", "crossing")])
def test_direct_id_handoff_or_crossing_stops_even_off_center(scene, reason):
    for side in (-1, 1):
        trace = []
        r = trial(scene, side=side, trace=trace)
        assert r["events"] == {"hold": 1.1, "reason": reason}
        held = [tuple(row[1:3]) for row in trace if row[0] >= 1.1]
        assert len(held) > 30 and len(set(held)) == 1
        assert not r["wrong_proposal"]
