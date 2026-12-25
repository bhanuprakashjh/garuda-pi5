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
