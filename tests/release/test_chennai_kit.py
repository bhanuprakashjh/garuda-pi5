"""The bench kit 1.2: what its session tool accepts and flags, and what its builder puts into the ZIP."""
import copy
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "release/chennai-1.2"
sys.path[:0] = [str(ROOT / "bench")]


def module(name):
    spec = importlib.util.spec_from_file_location("kit_" + name, KIT / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


session = module("session")
GOOD = dict(
    seconds=180, reid_ms=30.0, memory_free_min_mb=3000,
    observed=dict(duration_s=178.0, with_person=2600, with_selection=2580, four_crops=2600,
                  follow=dict(monitor_skipped=0, followed=2600, missed=26, missed_pct=1.0, misses_in_a_row={"1": 22, "2": 2}, longest_missed_ms=210.0,
                              losses=0, result_age_ms=dict(median=95.0, p95=120.0, max=180.0))),
    frame_gaps=dict(frames=2700, restarts=0, median_ms=66.0, p95_ms=80.0, max_ms=140.0, over_300_ms=0),
    soak=dict(process_instances_seen=1, sample_errors=0, processed_fps=dict(value=15.0), state_age_ms=dict(p95=150.0),
              local=dict(throttle=dict(known_samples=180, unknown_samples=0, samples_with_any_now_flag=0, past_flags_newly_set_during_run=[]),
                         vcgencmd_temp_c=dict(max=71.0), cpu_busy_percent=dict(per_core={"0": dict(time_weighted_mean=50.0)}))),
    workload=dict(exit="stopped at the end of the run", covered_s=180.0, result=dict(
        mode="replay", stopped_by="interrupted", runner_exit=0, wall_s=179.0, delay_ms=dict(p95=60.0),
        counts=dict(states=2600, pairs_sent=2600, frames_dropped_by_runner=0))))


def flags(label="3A", **edits):
    r = copy.deepcopy(GOOD)
    for path, value in edits.items():
        d = r
        *keys, last = path.split("__")
        for k in keys:
            d = d[k]
        d[last] = value
    return session.extract(label, r)["review"]


def test_monitor_losses_and_short_selection_do_not_report_a_clean_miss_rate():
    for skipped in (None, 1, 270):
        r = copy.deepcopy(GOOD)
        r["observed"]["follow"]["monitor_skipped"] = skipped
        a = session.extract("1A", r)
        assert "incomplete_event_stream" in a["review"]
        for k in ("missed_pct", "double_misses", "longest_missed_ms", "result_p95_ms", "losses"):
            assert a["metrics"][k] is None
    r = copy.deepcopy(GOOD)
    r["observed"]["follow"]["followed"] = 1
    a = session.extract("1A", r)
    assert "partial_target_coverage" in a["review"]
    assert a["metrics"]["missed_pct"] is None
    assert a["metrics"]["result_p95_ms"] == 120.


def test_a_good_run_of_each_case_raises_no_flag():
    assert flags("1A") == flags("2A") == flags("3A") == []


def test_a_few_frames_without_a_person_are_not_a_partial_load():
    assert flags("2A", observed__with_person=2590, observed__four_crops=2590) == []        # 4% of the frames show nobody
    assert "partial_four_crop_load" in flags("2A", observed__four_crops=2000)
    assert flags("2A", observed__with_person=1500, observed__four_crops=1500) == ["person_often_out_of_view"]


def test_why_the_vio_replay_stopped_is_in_the_summary():
    hot = dict(workload__result__stopped_by="temperature 80.4 C", workload__result__wall_s=61.0, workload__covered_s=61.0, workload__exit=0)
    assert flags(**hot) == ["vio_stopped_by_heat", "missing_or_short_vio"]
    assert flags(workload__exit="stopped at 83.5 C") == ["vio_stopped_by_heat", "missing_or_short_vio"]
    assert flags(workload__result__stopped_by="runner exited with -11", workload__covered_s=5.0) == ["vio_program_failed", "missing_or_short_vio"]
    assert flags(workload__result=None) [:2] == ["vio_program_failed", "missing_vio_latency"]
    assert "vio_stopped_by_heat" not in flags("2A", **hot)


def test_the_follow_measurements_are_reported_and_a_loss_is_flagged():
    r = session.extract("1A", copy.deepcopy(GOOD))["metrics"]
    assert (r["missed_pct"], r["double_misses"], r["longest_missed_ms"], r["losses"], r["result_p95_ms"]) == (1.0, 2, 210.0, 0, 120.0)
    assert flags("1A", observed__follow__losses=1) == ["selection_lost"]
    assert "missing_metrics" in flags("1A", observed__follow__missed_pct=None)


@pytest.mark.parametrize("temp,ok,warm", [(48.0, True, False), (60.0, True, True), (73.9, True, True), (75.0, False, None), (None, False, None)])
def test_a_warm_pi_may_start_and_says_so_a_hot_or_unknown_one_may_not(temp, ok, warm):
    if ok:
        assert session.start_temperature(dict(vcgencmd_temp_c=temp)) == temp
        assert ("warm_start" in session.review_start(temp)) is warm
    else:
        with pytest.raises(SystemExit):
            session.start_temperature(dict(vcgencmd_temp_c=temp))


def test_the_csi_camera_is_reported_by_the_name_the_detector_uses(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "STORE", tmp_path)
    for label, name in (("1A", "cm3"), ("1B", "oak"), ("1C", "usb"), ("1D", "something/else")):
        session.save(tmp_path / label / "bench.json", dict(version=session.VERSION, case=label, camera=name, distance="none", start_c=52.0))
        session.save(tmp_path / label / "load.json", GOOD)
    session.collect("pi", tmp_path / "out.json")
    out = session.read(tmp_path / "out.json")
    assert [a["camera"] for a in out["attempts"]] == ["csi (cm3)", "oak", "usb", "unknown"]
    assert out["version"] == "CHN-1.2" and out["attempts"][0]["metrics"]["start_c"] == 52.0


# ---- the builder -----------------------------------------------------------------------------------
build = module("build")


def test_the_bench_camera_is_the_checkout_with_reviewed_changes():
    source = (ROOT / "hosts/pi5/garuda_mono.py").read_text()
    kit = build.bench_camera(source, "CHN-1.2")
    assert '"bench_kit": "CHN-1.2"' in kit and "/home/garuda/garuda-sdk-deploy/hosts/pi5" not in kit
    assert '_state["publication"] = _state.get("publication", 0) + 1' in kit
    assert '"publication": s.get("publication")' in kit
    refusal = kit[kit.index('u.path == "/api/transmit"'):][:200]
    assert "409" in refusal and "bench only" in refusal and "_transmit.ask(" not in kit
    # The same rules applied to the source of 1.1 give the file that was reviewed and published.
    old = (ROOT / "release/chennai-1.1/overlay/hosts/pi5/garuda_mono.py").read_text()
    assert build.bench_camera(source, "CHN-1.1") == old
    with pytest.raises(SystemExit):
        build.bench_camera(source.replace("/api/transmit", "/api/other"), "CHN-1.2")


def test_the_pi_part_is_complete_and_has_nothing_that_talks_to_a_vehicle():
    pi = build.pi_files("0" * 40)
    assert {"session.py", "hosts/pi5/garuda_mono.py", "hosts/pi5/demo/controller.js", "bench/pi_load.py", "VIO/hosts/pi5/vio/vio-session.sh",
            "services/garuda-follow/onboard_command.py"} <= set(pi)
    assert not [n for n in pi if any(w in n for w in ("bridge", "live_onboard", "mavlink", "fc_", ".hef", "booth"))]
    assert pi["hosts/pi5/demo/controller.js"] == (ROOT / "hosts/pi5/demo/controller.js").read_bytes()
    text = b"\n".join(v for n, v in pi.items() if not n.endswith(".png"))
    assert b"CHN-1.1" not in text and b"garuda-results-1.1" not in text and b"pymavlink" not in text


def test_the_pages_name_one_version_and_the_table_reads_what_the_tool_writes():
    for name in ("BENCH.html", "START-HERE.html", "READ-FIRST.txt", "FEEDBACK.md"):
        text = (KIT / name).read_text()
        assert "1.2" in text and not re.search(r"(garuda|evaluation|kit|chn|results|bench)[-\s]*1\.1", text, re.I), name
    page = (KIT / "START-HERE.html").read_text()
    assert "'CHN-1.2'" in page and "CHN-1.1" not in page
    metrics = session.extract("3A", copy.deepcopy(GOOD))["metrics"]
    used = set(re.findall(r"\bm\.([a-z0-9_]+)", page))
    assert {"missed_pct", "double_misses", "losses", "result_p95_ms"} <= used <= set(metrics)
    bench = (KIT / "BENCH.html").read_text()
    for flag in ("warm_start", "vio_stopped_by_heat", "vio_program_failed", "person_often_out_of_view", "selection_lost", "partial_four_crop_load",
                 "partial_target_coverage", "incomplete_event_stream"):
        assert flag.replace("_", " ") in bench, flag


def test_a_built_zip_checks_out_and_a_changed_one_does_not(tmp_path):
    import zipfile

    payload = {"READ-FIRST.txt": b"x", "Pi/session.py": b"y"}
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    build.write_zip(a, payload)
    build.write_zip(b, dict(reversed(payload.items())))
    assert a.read_bytes() == b.read_bytes()                                                # order and clock do not matter
    assert build.read_zip(a) == payload
    with zipfile.ZipFile(a, "a") as z:
        z.writestr(build.NAME + "/extra.txt", "z")
    with pytest.raises(SystemExit):
        build.read_zip(a)
