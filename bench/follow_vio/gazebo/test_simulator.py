"""Sensor, camera and decision invariants without launching Gazebo."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[:2]]
from follow import Follow, observe
from mapping import StereoMap
from perception import calibration
from room import BASE, FX
from scenario import choreography


def stereo(two=False):
    a, b = np.zeros((2, 400, 640, 3), np.uint8)
    a[150:250, 280:360] = [255, 60, 5]
    if two:
        a[150:250, 125:205] = [255, 60, 5]
    b[:, :-10] = a[:, 10:]
    return observe((a, b))


def test_optical_axes_and_metric_depth():
    rig = calibration()["value0"]
    left, right = rig["T_imu_cam"]
    assert left["py"] - right["py"] == pytest.approx(BASE)
    assert rig["imu_update_rate"] == 250
    assert stereo()[0]["depth"] == pytest.approx(FX * BASE / 10)


def test_ambiguous_jersey_freezes_at_measured_position():
    c = Follow()
    c.update(0, np.zeros(3), 0, stereo())
    c.command[0] = 1.0
    c.update(0.064, np.array([0.5, 0, 0]), 0, stereo(True))
    assert c.mode == "hold" and c.reason == "ambiguous shirts"
    assert c.command[0] == 0.5
    c.update(0.128, np.zeros(3), 0, stereo())
    assert c.command[0] == 0.5


def test_matching_visual_does_not_resume_without_click():
    c = Follow()
    p = np.zeros(3)
    c.update(0, p, 0, stereo())
    c.update(0.064, p, 0, [])
    for i in range(2, 24):
        c.update(i * 0.064, p, 0, stereo())
    assert c.mode == "ask"
    np.testing.assert_allclose(c.command[:2], p[:2])
    c.update(24 * 0.064, p, 0, stereo(), click=True)
    assert c.mode == "recovered"


def test_paired_paths_are_identical():
    for t in np.arange(0, 26, 0.064):
        assert choreography("search", t) == choreography("passive", t) == choreography("masked", t)


def test_survey_needs_returns_beyond_one_side():
    m = StereoMap()
    assert m.detour() == []
    m.hits = {(27, y): 3 for y in (-6, -4, 4, 6)}
    m.rays = [np.tile([4.0, 0.0], (40, 1))]
    assert m.detour() == []
    m.rays = [np.tile([4.0, -1.8], (40, 1))]
    assert m.detour()[0][1] < 0
    m.hits[(26, -12)] = 3
    assert m.detour() == []


def test_mask_uses_each_box_and_clips_edges():
    from follow import person_boxes
    from perception import mask_people

    frame = np.zeros((400, 640, 3), np.uint8)
    frame[80:140, 0:60] = [255, 60, 5]
    frame[80:140, 440:500] = [5, 50, 255]
    mono = np.full(frame.shape[:2], 205, np.uint8)
    mask_people(mono, person_boxes(frame))
    assert mono[108, 20] == 90 and mono[108, 470] == 90
    assert mono[108, 280] == 205 and mono[108, -1] == 205
    assert frame[108, 20, 0] == 255


def test_world_speed_matching_and_reset_on_stale_input():
    from follow import SpeedMatch

    controller = SpeedMatch()
    axis = np.array([1.0, 0])
    for t in np.arange(0, 1, 0.064):
        controller.lead(t, t * 1.2 * axis, axis, 3.0)
    assert controller.speed == pytest.approx(1.2, abs=0.001)
    assert controller.lead(2.0, axis, axis, 3.5) == 0
    assert controller.speed == 0
    for t in np.arange(2.1, 3, 0.064):
        controller.lead(t, t * axis, axis, 6 - t)
    assert controller.speed == pytest.approx(0.0, abs=0.001)


def test_yaw_caps_and_matched_paths():
    from speeds import CASES, trajectory

    for a, b in (
        ("original", "raised"),
        ("original", "matched"),
        ("original", "buffer"),
        ("arc120", "arcfast"),
        ("corner25", "corner50"),
    ):
        for t in np.arange(0, 12, 0.064):
            assert trajectory(CASES[a], t) == trajectory(CASES[b], t)
    for name in ("arc120", "arcfast", "corner25", "corner50"):
        case = CASES[name]
        c = Follow(case=case)
        people = stereo()
        people[0]["offset"] = 0.45
        for i in range(10):
            old = c.command[2]
            c.update(i * 0.064, np.zeros(3), 0.0, people)
            assert abs(c.command[2] - old) == pytest.approx(0.064 * case.yaw_cap)
            assert not c.command[:2].any()


def test_damping_accounts_for_pending_heading_across_wrap():
    from speeds import CASES

    c = Follow(case=CASES["damped"])
    people = stereo()
    people[0]["offset"] = -0.13
    c.command[2] = -np.pi + 0.10
    c.update(0, np.zeros(3), np.pi - 0.10, people)
    assert c.command[2] == pytest.approx(-np.pi + 0.10)


def test_buffer_reduces_lead_only_when_moving():
    from follow import SpeedMatch

    axis = np.array([1.0, 0])
    for speed in (0.0, 1.2):
        a, b = SpeedMatch(), SpeedMatch()
        for t in np.arange(0, 1, 0.064):
            plain = a.lead(t, t * speed * axis, axis, 3.35)
            buffered = b.lead(t, t * speed * axis, axis, 3.35, buffer=True)
        if speed:
            assert 0 < buffered < plain
        else:
            assert buffered == pytest.approx(plain)


def test_booth_snapshot_uses_measured_box_and_never_commands_translation(monkeypatch):
    from booth_trial import snapshot

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "services/garuda-follow"))
    from live_onboard import validate
    from onboard_command import OnboardFollower

    camera = OnboardFollower()
    people = stereo()
    people[0]["box"] = [50, 130, 80, 110]
    snapshot(camera, 1_000_000_000, people)
    s = snapshot(camera, 1_064_000_000, people)
    cmd, _ = validate(s, 120.0, 120.0)
    assert cmd["yaw_rate"] < 0 and cmd["forward_vel"] == cmd["vertical_vel"] == 0.0
    assert validate(s, 401.0, 401.0)[0] is None
    for people in ([], stereo(True)):
        assert validate(snapshot(camera, 1_128_000_000, people), 100.0, 100.0)[0] is None


def test_brisk_and_normal_booth_trials_use_same_arc():
    from speeds import CASES, trajectory

    for fraction in np.linspace(0, 1, 101):
        expected = trajectory(CASES["booth25"], fraction * 6.0)
        for name in ("booth40", "booth50", "brisk40", "brisk50"):
            case = CASES[name]
            assert trajectory(case, fraction * 7.2 / case.speed) == pytest.approx(expected)
    assert trajectory(CASES["brisk50"], 15.0) == pytest.approx(expected)


# ---- the yaw bridge with missed detections, late deliveries and a frozen camera ----------------------
@pytest.fixture
def checkout():
    from booth_trial import upstream

    before = list(sys.path)
    yield upstream(None, "checkout")
    sys.path[:] = before


def jersey(x=500):
    people = stereo()
    people[0]["box"] = [x, 130, 80, 110]
    return people


def play(case, checkout, frames=60, x=500):
    """(ready time, snapshot) of each frame that leaves the simulated detector."""
    from booth_trial import Camera

    camera = Camera(checkout[2].OnboardFollower(), case)
    return [
        r
        for i in range(frames)
        if (r := camera.frame(int(i * 64e6) + 10**9, i * 0.064, jersey(x))) is not None
    ]


def test_injected_misses_reach_the_real_detector_rules(checkout):
    from speeds import CASES

    out = play(CASES["miss40"], checkout, 300)
    missed = [s for _, s in out if s["lock"]["coasting"]]
    assert 15 < len(missed) < 50 and len(out) == 300
    held = [s for s in missed if s["onboard"]["valid"]]
    assert held and all(s["onboard"]["unseen_ms"] > 0 and s["onboard"]["forward_vel"] == 0 for s in held)
    ages = [(ready - s["frame"]["seq"]) * 1e-6 for ready, s in out]
    assert set(np.round(ages)) == {100.0}
    assert checkout[1].validate(held[0], 100.0, 0.0)[0]["yaw_rate"] > 0


def test_late_deliveries_keep_their_order(checkout):
    from speeds import CASES

    ready = [r for r, _ in play(CASES["late40"], checkout, 300)]
    assert ready == sorted(ready)
    delay = np.array([r - s["frame"]["seq"] for r, s in play(CASES["late40"], checkout, 300)]) * 1e-6
    assert delay.min() == 100 and delay.max() == 250


@pytest.mark.parametrize("name,coasting", [("frozen40", True), ("frozenseen40", False)])
def test_a_frozen_camera_stops_on_the_chosen_kind_of_frame(checkout, name, coasting):
    from speeds import CASES

    out = play(CASES[name], checkout, 100)
    t = np.array([(s["frame"]["seq"] - 10**9) * 1e-9 for _, s in out])
    gap = int(np.argmax(np.diff(t)))
    assert np.diff(t)[gap] > 1.4 and t[gap] == pytest.approx(3.0, abs=0.07)
    assert out[gap][1]["lock"]["coasting"] is coasting
    after = [s for _, s in out[gap + 1 :]]
    assert after and not any(s["onboard"]["valid"] for s in after)     # nobody clicked: it stays on hold
