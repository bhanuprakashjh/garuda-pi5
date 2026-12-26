"""Pi load comparison: arithmetic on synthetic rows and one run against a small local server."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import pi_load as m  # noqa: E402


def frame(recv, seq, age=100., epoch="e:0", instance="p"):
    return dict(recv=recv, seq=seq, age_ms=age, epoch=epoch, instance=instance)


def test_gaps_are_between_captures_not_arrivals():
    # The third result arrives late, but its picture was taken on time.
    rows = [frame(1.00, 1), frame(1.07, 2), frame(1.60, 3, age=560.), frame(1.65, 4, age=543.)]
    g = m.frame_gaps(rows)
    assert g["frames"] == 4 and g["over_300_ms"] == 0 and g["max_ms"] == pytest.approx(70, abs=1)


def test_a_long_gap_is_counted_and_repeats_are_not_frames():
    rows = [frame(1.0, 1), frame(1.1, 1, age=200.), frame(1.5, 2), frame(1.57, 3)]
    g = m.frame_gaps(rows)
    assert g["frames"] == 3 and g["over_300_ms"] == 1 and g["max_ms"] == pytest.approx(500)


def test_a_restart_is_not_a_gap():
    g = m.frame_gaps([frame(1., 5), frame(9., 1, epoch="e:1"), frame(9.07, 2, epoch="e:1")])
    assert g["over_300_ms"] == 0 and g["restarts"] == 1


def test_click_age_is_the_worst_moment_to_click():
    # 100 ms old when sent, up to 80 ms until the page has a newer one, 40 ms there and back.
    c = m.click_age([frame(1.0, 1), frame(1.08, 2), frame(1.16, 3)], [40., 40.])
    assert c["p95_ms"] == pytest.approx(220) and c["over_700_ms"] == 0
    slow = m.click_age([frame(1.0, 1, age=400.), frame(1.2, 2, age=400.)], [150.])
    assert slow["over_700_ms"] == 1
    assert m.click_age([], [])["max_ms"] is None


class Fake(BaseHTTPRequestHandler):
    transmit = dict(request="off", listeners=dict(fc=dict(alive=False)))
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def state(self):
        n = int(time.monotonic() * 15)
        return dict(age_ms=90, frame=dict(seq=n, epoch="e:0", source="csi"), tracks=[], lock={}, distance={},
                    transmit=self.transmit,
                    stats=dict(instance="p", inferences=n, fps=15., temp_c=50., reid=dict(crops=2, ms=11.)))

    def do_GET(self):
        self.send_response(200); self.end_headers()
        if self.path.startswith("/api/events"):
            try:                                                # the detector idled until now: its last result is old
                self.wfile.write(b"data: " + json.dumps(dict(self.state(), age_ms=5000)).encode() + b"\n\n"); time.sleep(.1)
                while True:
                    self.wfile.write(b"data: " + json.dumps(self.state()).encode() + b"\n\n"); time.sleep(1 / 15)
            except OSError:
                return
        self.wfile.write(json.dumps(self.state()).encode())


@pytest.fixture
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Fake); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def test_a_run_with_a_second_workload_and_its_report(server, tmp_path):
    vio = ("import json,time;time.sleep(.3);print('noise');print(json.dumps(dict(stopped_by='end of input',"
           "counts=dict(pairs_sent=30,states=29,frames_dropped_by_runner=1),delay_ms=dict(median=40.,p95=54.,max=80.))))")
    a = m.run(server, "camera", 3, tmp_path / "a", interval=.5)
    b = m.run(server, "camera + VIO", 3, tmp_path / "b", command=[sys.executable, "-c", vio], interval=.5)
    assert a["frame_gaps"]["frames"] > 10 and a["frame_gaps"]["over_300_ms"] == 0 and a["workload"] is None
    assert b["workload"]["exit"] == 0 and b["workload"]["result"]["counts"]["states"] == 29
    assert b["workload"]["covered_s"] < 2                       # it ended early: the run was not loaded throughout
    text = m.report([tmp_path / "a", tmp_path / "b"])
    assert "| camera |" in text and "| camera + VIO |" in text and "29/30" in text
    assert "ended after" in text


def test_a_stopped_workload_may_still_write_its_summary(server, tmp_path):
    # garuda-vio's feeder writes its result on Ctrl+C, not on a plain kill.
    vio = ("import json,time\ntry: time.sleep(60)\nexcept KeyboardInterrupt: print(json.dumps(dict(stopped_by='interrupted',"
           "counts=dict(pairs_sent=20,states=20,frames_dropped_by_runner=0),delay_ms=dict(p95=50.))))")
    m.run(server, "vio", 2, tmp_path / "v", command=[sys.executable, "-c", vio], interval=.5)
    text = m.report([tmp_path / "v"])
    assert "20/20 poses" in text and "ended after" not in text


def test_click_ignores_the_idle_start(server, tmp_path):
    c = m.click(server, 3, tmp_path / "click.json")
    assert c["clicks"] > 5 and c["max_ms"] < 400 and json.loads((tmp_path / "click.json").read_text()) == c


def test_a_workload_still_running_at_the_end_is_stopped(server, tmp_path):
    r = m.run(server, "x", 2, tmp_path / "x", command=[sys.executable, "-c", "import time;time.sleep(60)"], interval=.5)
    assert r["workload"]["exit"] == "stopped at the end of the run"


@pytest.mark.parametrize("transmit", [dict(request="fc", listeners={}), dict(request="off", listeners=dict(fc=dict(alive=True)))])
def test_refuses_while_something_could_send_to_a_vehicle(server, tmp_path, monkeypatch, transmit):
    monkeypatch.setattr(Fake, "transmit", transmit)
    with pytest.raises(SystemExit, match="REFUSED"):
        m.run(server, "x", 2, tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_refuses_while_the_booth_bridge_runs(server, tmp_path):
    # The bridge reads the camera without registering there, so only its process shows it.
    script = tmp_path / "booth_yaw_bridge.py"; script.write_text("import time; time.sleep(30)")
    p = subprocess.Popen([sys.executable, str(script)])
    try:
        time.sleep(.3)
        with pytest.raises(SystemExit, match="booth_yaw_bridge"):
            m.run(server, "x", 2, tmp_path / "x")
    finally:
        p.kill(); p.wait()


# ---- how well the detector holds on to the selected person ---------------------------------------
def held(i, seen=True, asks=False, target=1, **over):
    """Frame i of a 10 frames/s camera whose results arrive 90 ms after the picture."""
    return dict(frame(1. + i * .1, i, age=90.), capture_ns=int(i * 1e8), target=target, target_seen=seen, asks=asks, **over)


def test_misses_are_counted_only_while_somebody_is_followed():
    rows = [held(0, target=None, seen=False), held(1), held(2, seen=False), held(3), held(4), held(5, seen=False),
            held(6, seen=False), held(7), held(8, seen=False, asks=True), held(9, seen=False, asks=True)]
    f = m.follow(rows)
    assert f["followed"] == 7 and f["missed"] == 3 and f["missed_pct"] == pytest.approx(100 * 3 / 7)
    assert f["misses_in_a_row"] == {"1": 1, "2": 1} and f["longest_missed_ms"] == pytest.approx(300)
    assert f["losses"] == 1


def test_a_miss_that_ends_in_a_loss_or_a_restart_is_not_joined_to_the_next_one():
    rows = [held(0), held(1, seen=False), held(2, seen=False, asks=True), held(3), held(4, seen=False),
            dict(held(5), epoch="e:1"), dict(held(6, seen=False), epoch="e:1"), dict(held(7), epoch="e:1")]
    f = m.follow(rows)
    assert f["missed"] == 3 and f["misses_in_a_row"] == {"1": 3} and f["losses"] == 1
    assert f["longest_missed_ms"] == pytest.approx(200)


def test_the_age_of_a_result_is_taken_when_it_first_arrives():
    rows = [held(0), dict(held(0), recv=1.05, age_ms=140.), held(1), held(2)]
    assert m.follow(rows)["result_age_ms"] == dict(median=90., p95=90., max=90.)


def test_nobody_followed_gives_no_rate_instead_of_zero():
    f = m.follow([held(0, target=None, seen=False)])
    assert f["followed"] == 0 and f["missed_pct"] is None and f["longest_missed_ms"] is None
    assert m.follow([])["result_age_ms"]["p95"] is None


def test_the_state_of_the_selected_person_is_read_from_the_published_result():
    s = dict(frame=dict(seq=4, epoch="e:0"), age_ms=80, tracks=[dict(id=7, label="person", coasting=True), dict(id=8, label="person", coasting=False)],
             stats=dict(instance="p", inferences=40, identity=dict(target=7, confirmed=False, needs_operator=False)))
    r = m.observed(s, 2.)
    assert (r["target"], r["target_seen"], r["asks"], r["person"], r["recv"]) == (7, False, False, True, 2.)
    s["tracks"][0]["coasting"] = False
    assert m.observed(s, 2.)["target_seen"] is True
    assert m.observed(dict(frame=dict(seq=1, epoch="e:0")), 1.)["target"] is None


def test_skipped_result_separates_runs_even_if_both_observed_frames_missed():
    rows = [held(2, publication=1), held(4, seen=False, publication=2),
            held(8, seen=False, publication=4), held(10, publication=5)]
    assert m.follow(rows)["monitor_skipped"] == 1
    assert m.follow(rows)["misses_in_a_row"] == {"1": 2}
    assert m.follow([rows[0], dict(rows[1], epoch="new")])["monitor_skipped"] is None
    assert m.follow([rows[0], dict(rows[1], instance="new")])["monitor_skipped"] is None
    assert m.follow(rows[:2])["monitor_skipped"] == 0  # captures can skip
    assert m.follow([held(1), held(2)])["monitor_skipped"] is None
    assert m.follow([held(1, publication=2), held(2, publication=2)])["monitor_skipped"] is None
