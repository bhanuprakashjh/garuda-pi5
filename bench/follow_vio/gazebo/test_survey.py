"""Pure offline planner checks. No simulated or physical devices."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[:2]]
from survey import LIMIT, Evidence, PoseGate, scan_heading, stale, validate_request


def test_repeated_views_and_conservative_free_rays():
    e = Evidence()
    pts = np.tile([2.0, 0.0], (40, 1))
    for _ in range(2):
        e.add(np.zeros(2), pts)
        assert (e.grid() == 0).all()
    e.add(np.zeros(2), pts)
    assert e.grid()[50, 40] == 2
    assert e.grid()[45, 40] == 1
    assert e.grid()[49, 40] == e.grid()[51, 40] == 0


def test_whole_segment_and_return_buffer():
    e = Evidence()
    a, b = (0.0, 0.0), (2.0, 0.0)
    assert e.why(a, b) == "unknown"
    e.clear.fill(4)
    assert not e.why(a, b)
    e.clear[45, 43] = 0
    assert e.why(a, b) == e.why(b, a) == "unknown"
    e.hit[45, 43] = 3
    assert e.why(a, b) == e.why(b, a) == "occupied"
    assert e.why(a, (9.0, 0.0)) == "unknown"


def test_time_guard_rejects_future_and_past():
    assert not stale(0, LIMIT)
    assert stale(LIMIT + 1, 0)
    assert stale(0, LIMIT + 1)


def test_sitl_input():
    q = {
        "kind": "sitl-request",
        "version": "CHN-INDOOR-1.0",
        "map": "loop-v1",
        "cells": [[9, 0], [9, -6]],
    }
    assert validate_request(q) == [[1.8, 0], [1.8, -1.2]]
    for update in [
        {"map": "another"},
        {"kind": "field"},
        {"version": ""},
        *(
            {"cells": c}
            for c in [
                [],
                [[1, 0]],
                [[2, False]],
                [[2.5, 0]],
                [[21, 0]],
                [[16, 0], [16, 5]],
                [[2, 3], [2, 3]],
                [[0, 0]],
                [[4, 0], [0, 0]],
                [[1, 3], [4, 4], [5, 5]],
            ]
        ),
    ]:
        with pytest.raises(ValueError):
            validate_request({**q, **update})


def test_incomplete_boot_is_not_a_score(tmp_path):
    from survey_score import evaluate

    (tmp_path / "scenario.txt").write_text("survey-wall")
    record = evaluate(tmp_path)
    assert record["outcome"] == "incomplete"
    assert not record["accepted"]


def test_survey_checks_config_before_starting_simulator(monkeypatch, tmp_path):
    import run

    monkeypatch.setattr(run, "__file__", str(tmp_path / "gazebo" / "run.py"))
    with pytest.raises(FileNotFoundError, match="simulation_config.json"):
        run.run(tmp_path, tmp_path, tmp_path, "survey-loop")


# ---- a short interruption of the pose estimate -----------------------------------------------------
STEP = 0.064
HERE = np.array([1.0, 0.0, 1.35])


def feed(gate, t, seconds, old, pos=HERE, yaw=0.0):
    """Frames for some time. Returns (time, how many of them allowed the mission to go on)."""
    going = 0
    for _ in range(round(seconds / STEP)):
        t += STEP
        going += gate.check(t, old, pos, yaw)
    return t, going


def test_a_late_solver_answer_pauses_the_mission_and_then_it_goes_on():
    gate = PoseGate()
    t, going = feed(gate, 0.0, 2.0, False)
    assert going == 31
    t, going = feed(gate, t, 0.45, True)
    assert going == 0
    t, going = feed(gate, t, 0.45, False, HERE + [0.08, 0.0, 0.0])
    assert going == 0                                         # fresh again, not yet for half a second
    t, going = feed(gate, t, 1.0, False, HERE + [0.08, 0.0, 0.0])
    assert going >= 14 and gate.count == 1
    assert 0.9 < gate.paused < 1.1                            # the mission clock leaves this time out


def test_an_estimate_that_stays_away_ends_the_mission():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.9, True)
    with pytest.raises(ValueError, match="too long"):
        feed(gate, t, 0.3, True)


def test_an_estimate_that_keeps_dropping_out_ends_the_mission():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    with pytest.raises(ValueError, match="too long"):         # never fresh for half a second
        for _ in range(20):
            t, _ = feed(gate, t, 0.2, True)
            t, _ = feed(gate, t, 0.2, False)
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    with pytest.raises(ValueError, match="too often"):
        for _ in range(4):
            t, _ = feed(gate, t, 0.3, True)
            t, _ = feed(gate, t, 2.0, False)


@pytest.mark.parametrize(
    "pos,yaw",
    [(HERE + [0.4, 0.0, 0.0], 0.0), (HERE + [0.0, 0.0, 0.4], 0.0), (HERE, 0.3), (HERE, -0.3)],
)
def test_an_estimate_that_comes_back_somewhere_else_ends_the_mission(pos, yaw):
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.3, True)
    with pytest.raises(ValueError, match="elsewhere"):
        feed(gate, t, 0.1, False, pos, yaw)


def test_heading_continuity_works_across_the_half_turn():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False, yaw=np.pi - 0.02)
    t, _ = feed(gate, t, 0.3, True, yaw=np.pi - 0.02)
    t, going = feed(gate, t, 1.0, False, yaw=-np.pi + 0.02)
    assert going > 0


def test_no_flight_starts_on_a_pose_that_is_already_late():
    with pytest.raises(ValueError, match="no pose"):
        PoseGate().check(0.0, True, HERE, 0.0)


def test_the_mission_holds_one_point_and_does_not_follow_its_own_drift():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.4, True)
    assert gate.spot == pytest.approx(HERE)
    for i in range(4):  # still rolling out while the pose settles
        t, going = feed(gate, t, STEP, False, HERE + [0.05 * (i + 1), 0.0, 0.0])
        assert going == 0 and gate.spot == pytest.approx(HERE)


def test_a_pause_before_the_scan_never_turns_the_vehicle_backwards():
    assert scan_heading(-1.0) == scan_heading(0.0) == 0.0
    assert scan_heading(2.0) == pytest.approx(0.92)
    assert scan_heading(60.0) == pytest.approx(2 * np.pi)


def cruise(gate, t, frames, pos, step=STEP):
    """Steady flight at the speeds the mission commands. Returns (time, position, heading)."""
    yaw = 0.0
    for _ in range(frames):
        t += step
        pos, yaw = pos + [0.48 * step, 0.0, 0.0], yaw + 0.46 * step
        assert gate.check(t, False, pos, yaw)
    return t, pos, yaw


def test_a_jump_ends_the_mission_at_any_time_not_only_right_after_an_interruption():
    for shift, turn in (([1.0, 0.0, 0.0], 0.0), ([0.0, 0.0, 0.3], 0.0), ([0.0, 0.0, 0.0], 0.5)):
        gate = PoseGate()
        t, pos, yaw = cruise(gate, 0.0, 40, HERE)
        with pytest.raises(ValueError, match="elsewhere"):
            gate.check(t + STEP, False, pos + shift, yaw + turn)


@pytest.mark.parametrize("wait", range(0, 12))
def test_a_jump_is_found_in_every_frame_of_the_recovery_and_after_it(wait):
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.4, True)
    for _ in range(wait):
        t, _ = feed(gate, t, STEP, False)
    with pytest.raises(ValueError, match="elsewhere"):
        gate.check(t + STEP, False, HERE + [0.5, 0.0, 0.0], 0.0)


def test_an_error_that_creeps_in_during_the_recovery_is_measured_from_before_it():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.4, True)
    with pytest.raises(ValueError, match="elsewhere"):
        for i in range(8):
            t, _ = feed(gate, t, STEP, False, HERE + [0.15 * (i + 1), 0.0, 0.0])


def test_missing_camera_frames_are_an_interruption_like_a_late_pose():
    gate = PoseGate()
    t, pos, yaw = cruise(gate, 0.0, 40, HERE)
    t += 0.45                                                    # seven frames that never came
    before, pos = pos, pos + [0.2, 0.0, 0.0]
    assert not gate.check(t, False, pos, yaw)
    assert gate.count == 1 and gate.spot == pytest.approx(before)
    t, going = feed(gate, t, 0.45, False, pos, yaw)
    assert going == 0
    t, going = feed(gate, t, 0.45, False, pos, yaw)
    assert going > 0
    assert 0.85 < gate.paused < 1.05                             # the gap itself counts as pause
    with pytest.raises(ValueError, match="too long"):
        gate.check(t + 1.5, False, pos, yaw)


def test_frames_missing_during_the_recovery_restart_the_half_second():
    gate = PoseGate()
    t, _ = feed(gate, 0.0, 1.0, False)
    t, _ = feed(gate, t, 0.3, True)
    t, going = feed(gate, t, 0.2, False)
    t += 0.4
    t, more = feed(gate, t, 0.4, False)
    assert going == more == 0
    assert feed(gate, t, 0.3, False)[1] > 0


def test_steady_flight_with_an_occasional_lost_frame_is_not_disturbed():
    gate = PoseGate()
    t, pos, _ = cruise(gate, 0.0, 200, HERE)
    cruise(PoseGate(), 0.0, 200, HERE, step=0.128)
    assert gate.count == 0


@pytest.mark.parametrize("hold,drift,alarm,checks", [
    (True, .32, 4.6, (True, True, True)),
    (False, .56, 4.6, (False, False, True)),
    (True, .32, 3.2, (True, True, False)),
    (True, .56, 4.6, (True, False, True)),
])
def test_camera_outage_scored_after_last_frame(hold, drift, alarm, checks):
    from types import SimpleNamespace
    pytest.importorskip("pyulog")
    from survey_score import dark_evidence

    def dataset(times, **fields):
        return SimpleNamespace(data=dict(timestamp=np.array(times) * 1e6 + 2e6, **fields))

    point = .82 if hold else 1.31
    tables = {
        "vehicle_land_detected": dataset([-1, 4.4, 6.4], landed=[0, 1, 1]),
        "vehicle_status": dataset([-1, alarm, 6.4], failsafe=[0, 1, 0]),
        "vehicle_local_position_groundtruth": dataset(
            [-1, 0, .8, 6.4], x=[0] * 4, y=[.5, .82, .82 + drift, .82]),
        "trajectory_setpoint": dataset(
            [-.1, .28, .5, .7, .91], **{"position[0]": [0] * 5, "position[1]": [1.31] + [point] * 4}),
    }
    measures, result = dark_evidence(SimpleNamespace(get_dataset=tables.get), dict(n=2e9, pos=[.82, 0, 1.35]))
    assert measures["camera_stop_drift_m"] == pytest.approx(drift)
    assert tuple(result[k] for k in ("held_first", "stayed_put", "no_airborne_failsafe")) == checks
