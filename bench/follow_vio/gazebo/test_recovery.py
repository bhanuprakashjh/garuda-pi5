"""Replay recorded sim poses into survey.fly with a fixed survey and an in-memory sink.
The changing world, live depth, solver and vehicle dynamics are NOT rerun here.
No sockets are opened. Only a synthetic time gap or a known discontinuity is added.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[:2]]
import survey

DATA = Path(__file__).resolve().parent
TRACE = json.loads((DATA / "recovery-fixture.json").read_text())
ROWS = TRACE["samples"]
INDEX = TRACE["first_fresh"]
END = TRACE["original_resume"]
DARK = INDEX - 20  # on the way out, before the interruption


class EndOfReplay(Exception):
    pass


class Recorded:
    def __init__(self, fault):
        self.tick = ROWS[0]["n"] - round(ROWS[0]["t"]* 1e9) - 2_500_000_000
        self.i = -1
        self.fault = fault

    def delay(self, seconds):
        pass  # The recorded timestamps already include two interruptions.

    @property
    def frame(self):
        self.i += 1
        if ((self.fault == "no-samples" and self.i == INDEX + 1) or
                (self.fault == "sparse" and self.i == INDEX + 2)):
            self.i = END
        if self.fault == "dark" and self.i > DARK:  # the gyro goes on, the camera does not
            self.tick = ROWS[DARK]["n"] + (self.i - DARK) * 20_000_000
            if self.i > DARK + 100:
                raise EndOfReplay()
            return ROWS[DARK]["n"], None
        if self.i > END:
            raise EndOfReplay()
        r = ROWS[self.i]
        pos = np.array(r["pos"])
        for name, offset in [("first", 0), ("second", 1), ("late", 6)]:
            if self.fault == name and self.i >= INDEX + offset:
                pos[0] += 1.0
        yaw = r["yaw"]
        if self.fault == "heading" and self.i == INDEX + 5:
            yaw += 1.0
        self.latest = r["ts"], pos, yaw
        self.state = dict(t_ns=r["ts"], v=r["v"], p=pos)
        return r["n"], None


class LocalOnly:
    def getsockname(self):
        return ("127.0.0.1", 0)

    def __init__(self):
        self.reader, self.sent = survey.mav.MAVLink(None), []

    def sendto(self, packet, address):
        self.sent += [(m.y, m.x) for m in self.reader.parse_buffer(packet)]


class FixedGrid(survey.Evidence):
    def add(self, origin, points):
        return 4  # Screen for a localization problem with plausible depth coverage.

    def grid(self):
        return np.array(TRACE["grid"])


class DepthStub:
    def project(self, *args):
        return None


def replay(tmp_path, monkeypatch, fault, link=None):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(survey, "Evidence", FixedGrid)
    monkeypatch.setattr(survey, "StereoMap", DepthStub)
    try:
        survey.fly(Recorded(fault), lambda *_: None, lambda *_: None, link or LocalOnly(), 0,
                   "survey-stall", 1)
    except EndOfReplay:
        pass
    except ValueError as exc:
        if "pose came back elsewhere" in str(exc) or "pose interrupted" in str(exc):
            return False
        raise
    log = [json.loads(row) for row in Path("mission.jsonl").read_text().splitlines()]
    assert log[-1]["n"] == ROWS[END]["n"]
    assert log[-2]["holding"] and log[-2]["phase"] == "out"
    return log[-1]["phase"] == "out" and not log[-1]["holding"]


def test_unmodified_trace_holds_one_point_and_resumes(tmp_path, monkeypatch):
    link = LocalOnly()
    assert replay(tmp_path, monkeypatch, "normal", link)
    assert np.ptp([r["pos"][0] for r in ROWS[INDEX:END]]) > 0.05  # still rolling out meanwhile
    assert np.ptp(link.sent[INDEX:END], axis=0) == pytest.approx([0.0, 0.0])


@pytest.mark.parametrize("fault", ["first", "second", "late", "no-samples", "sparse", "heading"])
def test_unsteady_or_missing_updates_do_not_resume(tmp_path, monkeypatch, fault):
    assert not replay(tmp_path, monkeypatch, fault)


def test_a_camera_that_stops_ends_the_mission(tmp_path, monkeypatch):
    """The mission waits for frames; without this check it would wait for them until the deadline."""
    with pytest.raises(ValueError, match="no camera frames"):
        replay(tmp_path, monkeypatch, "dark")


def test_the_vehicle_is_told_to_hold_as_soon_as_frames_are_late(tmp_path, monkeypatch):
    """Without a new command it would fly on to the last one, up to half a metre ahead."""
    link = LocalOnly()
    with pytest.raises(ValueError, match="no camera frames"):
        replay(tmp_path, monkeypatch, "dark", link)
    here = ROWS[DARK]["pos"][:2]
    cruising, holding = link.sent[: DARK + 1], link.sent[DARK + 1 :]
    assert np.linalg.norm(np.subtract(cruising[-1], here)) > 0.2
    assert 12 <= len(holding) <= 15  # every 60 ms on this clock, from 0.18 s to 1 s after the last frame
    assert np.allclose(holding, here, atol=1e-6)
