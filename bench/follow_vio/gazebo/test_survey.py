"""Pure offline planner checks. No simulated or physical devices."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[:2]]
from survey import LIMIT, Evidence, stale, validate_request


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
