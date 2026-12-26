#!/usr/bin/env python3
"""Chennai bench supervisor. Record pauses active camera services temporarily. No upload or aircraft link."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "bench"))
import pi_load as load
import oak_soak

HOME = Path.home()
STORE = HOME / "garuda-results-1.2"
VIO = ROOT / "VIO/hosts/pi5/vio/vio-session.sh"
BASE = "http://127.0.0.1:8098"
VERSION = "CHN-1.2"
START_MAX_C, WARM_C = 75.0, 60.0  # the replay stops itself at 80 C; above 60 C a run is marked as a warm start
CAMERAS = {"cm3": "csi (cm3)", "oak": "oak", "usb": "usb"}  # names the detector publishes


def require(ok, msg):
    if not ok:
        raise SystemExit("STOP  " + msg)


def num(v):
    return v if type(v) in (float, int) and math.isfinite(v) else None


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
    print("Saved", p)


def code(s):
    if not re.fullmatch("[123][A-Z]", s):
        raise argparse.ArgumentTypeError("Use 1A, 2A, 3A, 1B etc.")
    return s


def guard():
    require(
        sys.platform.startswith("linux") and (Path("/proc") / "self").exists(),
        "Use the Pi for this step.",
    )
    load.refuse_near_a_vehicle({})
    for f in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = f.read_bytes().split(b"\0")
        except OSError:
            continue
        if any(
            os.path.basename(a) in {b"fc_bridge.py", b"mav_eth_test.py", b"live_onboard.py"}
            for a in args
        ):
            raise SystemExit("STOP  A flight bridge or test sender is running.")


def environment(case):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GARUDA_MONO_")}
    cfg = HOME / "booth/garuda-mono.env"
    require(cfg.is_file(), "Missing ~/booth/garuda-mono.env")
    for line in cfg.read_text().splitlines():
        vals = shlex.split(line, comments=True)
        if not vals:
            continue
        if vals[0] == "export":
            vals = vals[1:]
        require(
            len(vals) == 1 and "=" in vals[0],
            "Review the booth environment file. Use simple KEY=value lines.",
        )
        k, v = vals[0].split("=", 1)
        if k.startswith("GARUDA_MONO_"):
            env[k] = v
    require(
        env.get("GARUDA_MONO_MOUNT") == "vehicle",
        "Expected the vehicle booth settings. Do not change a deployment for this check.",
    )
    env.pop("GARUDA_MONO_REID_HEF", None)
    env.pop("GARUDA_MONO_REID_BENCH_CROPS", None)
    env["GARUDA_MONO_RECOVERY"] = "operator"
    models = HOME / "garuda-sdk-deploy/models"
    env.setdefault("GARUDA_MONO_YOLO", str(models / "yolo26m.hef"))
    require(Path(env["GARUDA_MONO_YOLO"]).is_file(), "Missing detector model")
    if case > 1:
        require(
            (models / "osnet_x1_0.hef").is_file(), "Missing OSNet model. Leave cases 2 and 3 pending."
        )
        env.update(GARUDA_MONO_REID_HEF=str(models / "osnet_x1_0.hef"), GARUDA_MONO_REID_BENCH_CROPS="4")
    return env


def record():
    guard()
    py = Path(os.getenv("GARUDA_VIO_PYTHON", HOME / ".venvs/oak-bringup-3.12.1/bin/python"))
    require(os.access(py, os.X_OK), "Missing OAK Python environment")
    require(
        not (Path(os.getenv("GARUDA_VIO_DATA", HOME / "garuda-vio")) / "sessions/load-test").exists(),
        "The load-test recording already exists. Preserve it. Use another GARUDA_VIO_DATA directory for a replacement.",
    )
    os.environ["OAK_CAMERA_SERVICES"] = "garuda-mono garuda-oak garuda-oak-preview"
    os.execvp("bash", ["bash", str(VIO), "record", "200", "load-test"])


def recording():
    path = Path(os.getenv("GARUDA_VIO_DATA", HOME / "garuda-vio")) / "sessions/load-test"
    build = Path(os.getenv("GARUDA_VIO_BUILD", HOME / "garuda-vio-build"))
    py = Path(os.getenv("GARUDA_VIO_PYTHON", HOME / ".venvs/oak-bringup-3.12.1/bin/python"))
    require(os.access(py, os.X_OK), "Missing OAK Python environment")
    require(
        os.access(build / "basalt/build/release/garuda_vio_live", os.X_OK)
        and (build / "config/oak-shipped.json").is_file(),
        "Missing Pi VIO build or configuration",
    )
    require(
        all(
            (path / k).is_file()
            for k in ("session.json", "frames.jsonl", "imu.jsonl", "calibration.json")
        ),
        "Missing VIO recording",
    )
    s = read(path / "session.json")
    require(
        s.get("complete") is True and s.get("requested", {}).get("seconds", 0) >= 200,
        "Use a complete recording of at least 200 s",
    )
    return path


def prepare(case, launch):
    guard()
    env = environment(case)
    if case == 3:
        recording()
    subprocess.run([sys.executable, "-c", "import hailo_platform, cv2, numpy"], check=True, env=env)
    print(
        "Case",
        case,
        "camera",
        env.get("GARUDA_MONO_CAM", "auto"),
        "ReID crops",
        env.get("GARUDA_MONO_REID_BENCH_CROPS", 0),
        flush=True,
    )
    if not launch:
        return
    status = subprocess.run(["systemctl", "is-active", "garuda-mono"], capture_output=True, text=True)
    require(
        status.stdout.strip() == "inactive",
        "Check garuda-mono. It must be inactive before starting this copy.",
    )
    os.chdir(ROOT)
    os.execve(sys.executable, [sys.executable, "-B", "-u", str(ROOT / "hosts/pi5/garuda_mono.py")], env)


def validate(state, n):
    load.refuse_near_a_vehicle(state)
    st = state.get("stats") or {}
    require(
        st.get("bench_kit") == VERSION and (state.get("transmit") or {}).get("request") == "off",
        "Start this kit’s camera and check sender status",
    )
    require(
        (st.get("capabilities") or {}).get("mount") == "vehicle" and st.get("recovery") == "operator",
        "Unexpected camera mode",
    )
    require(
        (st.get("identity") or {}).get("confirmed") and 0 <= state.get("age_ms", -1) <= 400,
        "Open /demo and select a visible person. Check the feed.",
    )
    require(
        ("reid" in st) == (n > 1) and st.get("bench_crops") == (4 if n > 1 else 0),
        "Wrong camera case. Restart the foreground process.",
    )
    if n > 1:
        require(st["reid"].get("crops") == 4, "Wait for four valid ReID crops with someone in view")
    return st.get("capabilities") or {}


def start_temperature(reading):
    t = num((reading or {}).get("vcgencmd_temp_c"))
    require(t is not None, "Check vcgencmd. The temperature is unknown.")
    require(t < START_MAX_C, f"The Pi is at {t:.0f} C. Let it cool below {START_MAX_C:.0f} C.")
    return t


def review_start(t):
    return [] if num(t) is None or t < WARM_C else ["warm_start"]


def run(label):
    guard()
    n = int(label[0])
    dest = STORE / label
    require(
        not dest.exists() and not dest.with_suffix(".workload.log").exists(),
        "Attempt already exists. Use a new letter.",
    )
    caps = validate(load.get(BASE), n)
    start_c = start_temperature(oak_soak.read_vcgencmd())
    cmd = None
    if n == 3:
        source = recording()
        os.environ["GARUDA_VIO_CONFIG"] = "oak-shipped"
        name = "load-" + label + "-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        cmd = ["bash", str(VIO), "replay", str(source), name]
    print("Starting", label, "for 180 s. Keep the local browser open.", flush=True)
    res = load.run(BASE, label, 180, dest, cmd)
    save(
        dest / "bench.json",
        dict(
            version=VERSION,
            case=label,
            camera=caps.get("camera"),
            distance=caps.get("distance_source"),
            start_c=start_c,
        ),
    )
    print(load.report([dest]))
    print("Review flags", extract(label, res)["review"] + review_start(start_c))


def extract(label, result):
    # Numeric allowlist. Omit paths, network addresses, commands, labels from logs and all raw captures.
    r = result
    s = r["soak"]
    g = r["frame_gaps"]
    o = r.get("observed", {})
    local = s.get("local") or {}
    thr = local.get("throttle") or {}
    w = r.get("workload") or {}
    v = w.get("result") or {}
    counts = v.get("counts") or {}
    f = o.get("follow") or {}
    flags = []

    def flag(cond, reason):
        if cond:
            flags.append(reason)

    flag(
        r.get("seconds") != 180 or o.get("duration_s", 0) < 175 or g["frames"] < 2, "partial_observation"
    )
    flag(g.get("restarts") != 0 or s.get("process_instances_seen") != 1, "restart_or_missing_process")
    flag(g["over_300_ms"] > 0, "capture_gap")
    flag(s.get("sample_errors") != 0, "missing_samples")
    flag(not thr.get("known_samples") or thr.get("unknown_samples") != 0, "unknown_power")
    flag(
        thr.get("samples_with_any_now_flag") or thr.get("past_flags_newly_set_during_run"),
        "power_or_thermal_flags",
    )
    flag(not o.get("with_selection"), "no_confirmed_selection")
    flag(f.get("losses"), "selection_lost")
    flag((f.get("followed") or 0) < .9 * g["frames"], "partial_target_coverage")
    flag(f.get("monitor_skipped") != 0, "incomplete_event_stream")
    # A frame without anybody in it has nothing to crop: compare with the frames that show a person.
    person = o.get("with_person") or 0
    flag(person < 0.9 * g["frames"], "person_often_out_of_view")
    if label[0] != "1":
        flag(not o.get("four_crops") or not r.get("reid_ms"), "missing_reid")
        flag((o.get("four_crops") or 0) < 0.9 * person, "partial_four_crop_load")
    if label[0] == "3":
        stopped, ended = str(v.get("stopped_by") or ""), str(w.get("exit"))
        heat = stopped.startswith("temperature") or ended.startswith("stopped at ") and ended.endswith(" C")
        flag(heat, "vio_stopped_by_heat")
        flag(not heat and (not v or v.get("runner_exit") != 0 or stopped.startswith("runner")), "vio_program_failed")
        flag(num((v.get("delay_ms") or {}).get("p95")) is None, "missing_vio_latency")
        flag(
            v.get("mode") != "replay"
            or v.get("runner_exit") != 0
            or not counts.get("states")
            or not counts.get("pairs_sent")
            or (v.get("wall_s") or 0) < 175
            or (w.get("covered_s") or 0) < 175
            or w.get("exit") not in (0, "stopped at the end of the run"),
            "missing_or_short_vio",
        )
        flag(counts.get("frames_dropped_by_runner") != 0, "vio_drops_or_unknown")
    cores = (local.get("cpu_busy_percent") or {}).get("per_core", {})
    cpu = [num(x.get("time_weighted_mean")) for x in cores.values()]
    metrics = dict(
        seconds=r["seconds"],
        observed_s=o.get("duration_s"),
        frames=g["frames"],
        gaps=g["over_300_ms"],
        longest_gap_ms=g["max_ms"],
        restarts=g.get("restarts"),
        fps=(s.get("processed_fps") or {}).get("value"),
        age_p95_ms=(s.get("state_age_ms") or {}).get("p95"),
        with_person=o.get("with_person"),
        confirmed=o.get("with_selection"),
        four_crops=o.get("four_crops"),
        reid_ms=r.get("reid_ms"),
        peak_c=(local.get("vcgencmd_temp_c") or {}).get("max"),
        cpu_pct=sum(cpu) / len(cpu) if cpu and None not in cpu else None,
        free_mb=r.get("memory_free_min_mb"),
        power_flags=thr.get("samples_with_any_now_flag"),
        vio_states=counts.get("states"),
        vio_pairs=counts.get("pairs_sent"),
        vio_dropped=counts.get("frames_dropped_by_runner"),
        vio_p95_ms=(v.get("delay_ms") or {}).get("p95"),
        vio_s=v.get("wall_s"),
        monitor_skipped=f.get("monitor_skipped"),
        followed=f.get("followed"),
        missed_pct=f.get("missed_pct"),
        double_misses=sum(n for k, n in (f.get("misses_in_a_row") or {}).items() if int(k) > 1),
        longest_missed_ms=f.get("longest_missed_ms"),
        losses=f.get("losses"),
        result_p50_ms=(f.get("result_age_ms") or {}).get("median"),
        result_p95_ms=(f.get("result_age_ms") or {}).get("p95"),
    )
    flag(
        any(
            num(metrics[key]) is None
            for key in ("fps", "peak_c", "age_p95_ms", "cpu_pct", "free_mb", "longest_gap_ms", "missed_pct", "result_p95_ms")
        ),
        "missing_metrics",
    )
    if f.get("monitor_skipped") != 0 or "partial_target_coverage" in flags:
        # These values would describe a biased subset or imply continuity we cannot prove.
        for name in ("missed_pct", "double_misses", "longest_missed_ms", "losses"):
            metrics[name] = None
    if f.get("monitor_skipped") != 0:
        metrics["result_p50_ms"] = metrics["result_p95_ms"] = None
    flag((num(metrics["age_p95_ms"]) or 0) > 400, "result_age")
    return dict(case=label, metrics={k: num(x) for k, x in metrics.items()}, review=flags)


def click_metrics(label, c):
    metrics = {
        k: num(c.get(k))
        for k in (
            "seconds",
            "clicks",
            "round_trip_ms",
            "observed_s",
            "rtt_samples",
            "p95_ms",
            "max_ms",
            "over_700_ms",
        )
    }
    flags = []
    if (
        None in metrics.values()
        or not c.get("clicks")
        or not c.get("rtt_samples")
        or (c.get("observed_s") or 0) < 55
    ):
        flags.append("missing_click_samples")
    if c.get("over_700_ms"):
        flags.append("estimated_late_clicks")
    return dict(case=label, metrics=metrics, review=flags)


def collect(kind, out):
    items = []
    for p in sorted(STORE.glob("[123][A-Z]" if kind == "pi" else "[123][A-Z].json")):
        label = p.stem
        try:
            if kind == "pi":
                meta = read(p / "bench.json")
                item = extract(label, read(p / "load.json"))
                item["camera"] = CAMERAS.get(meta.get("camera"), "unknown")
                distance = meta.get("distance")
                item["distance"] = distance if distance in ("stereo", "mono_estimate", "none") else "unknown"
                item["metrics"]["start_c"] = num(meta.get("start_c"))
                item["review"] += review_start(meta.get("start_c"))
            else:
                item = click_metrics(label, read(p))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            item = dict(case=label, metrics={}, review=["incomplete_attempt"])
        print(label, ", ".join(item["review"]) or "recorded")
        items.append(item)
    require(items, "No attempts found on this computer")
    save(out, dict(version=VERSION, kind=kind, attempts=items))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("check", "camera"):
        sub.add_parser(name).add_argument("case", choices=[1, 2, 3], type=int)
    sub.add_parser("measure").add_argument("label", type=code)
    sub.add_parser("record")
    c = sub.add_parser("click")
    c.add_argument("label", type=code)
    c.add_argument("--base", default="http://10.43.0.1:8098")
    c = sub.add_parser("collect")
    c.add_argument("kind", choices=["pi", "laptop"])
    c.add_argument("out", type=Path)
    a = parser.parse_args()
    if a.action in ("check", "camera"):
        prepare(a.case, a.action == "camera")
    if a.action == "measure":
        run(a.label)
    if a.action == "record":
        record()
    if a.action == "click":
        base = a.base.rstrip("/")
        st = load.get(base).get("stats") or {}
        require(
            st.get("bench_kit") == VERSION and st.get("bench_crops") == (0 if a.label[0] == "1" else 4),
            "Wrong camera or kit",
        )
        path = STORE / (a.label + ".json")
        require(not path.exists(), "Attempt already exists. Use a new letter.")
        result = load.click(base, 60)
        save(path, result)
        print(click_metrics(a.label, result))
    if a.action == "collect":
        collect(a.kind, a.out)


if __name__ == "__main__":
    main()
