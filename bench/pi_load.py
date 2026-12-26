#!/usr/bin/env python3
"""How much can this Pi run at once? Compares workloads on the running camera service.

  on the Pi      pi_load.py run --label camera --seconds 180 --out ~/pi-load/camera
                 pi_load.py run --label "camera + VIO" --seconds 180 --out ~/pi-load/vio -- COMMAND...
  on the laptop  pi_load.py click --base http://10.43.0.1:8098 --seconds 60 --out click.json
  afterwards     pi_load.py report ~/pi-load/camera ~/pi-load/vio

It only reads from the camera service, starts the one COMMAND it was given and stops that again.
It changes no setting and refuses to run while the booth bridge or another sender is running.

Three numbers decide more than the frame rate:
  gaps over 0.3 s   the camera treats a longer gap between processed frames as a lost person, so
                    each one costs the operator a click (mono_identity.FLICKER_S)
  click age         a click must reach the camera within 0.7 s of the picture it was made on
                    (mono_state.CLICK_WINDOW_S)
  throttled         results from a hot or underpowered Pi say nothing about a healthy one
"""
import argparse
import json
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import urlopen

import oak_soak
from oak_soak import num, pct

GAP_MS, CLICK_MS, HOT_C = 300, 700, 83.0


def get(base, path="/api/state", timeout=3):
    with urlopen(base + path, timeout=timeout) as r:
        return json.load(r)


def observed(s, now):
    """What the measurements need from one published result."""
    stats, frame, tracks = s.get("stats") or {}, s["frame"], s.get("tracks") or []
    who, reid = stats.get("identity") or {}, stats.get("reid") or {}
    seen = {t.get("id") for t in tracks if t.get("label") == "person" and not t.get("coasting")}
    return dict(recv=now, seq=frame["seq"], epoch=frame["epoch"], age_ms=s.get("age_ms"), instance=stats.get("instance"),
                capture_ns=frame.get("capture_host_ns"), done=stats.get("inferences"), publication=stats.get("publication"),
                crops=reid.get("crops"), reid_ms=reid.get("ms"),
                person=bool(seen), selected=bool(who.get("confirmed")), target=who.get("target"),
                target_seen=who.get("target") is not None and who["target"] in seen, asks=bool(who.get("needs_operator")))


def watch(base, stop, rows, clock=time.monotonic):
    """Every result the service publishes, with its arrival time here."""
    while not stop.is_set():
        try:
            with urlopen(base + "/api/events", timeout=3) as r:
                for line in r:
                    if stop.is_set():
                        return
                    if line.startswith(b"data: "):
                        s, now = json.loads(line[6:]), clock()
                        rows.append(observed(s, now))
        except (OSError, ValueError, KeyError):
            stop.wait(.5)


def settled(rows, s=1.):
    """Without the first second: the detector idles until somebody watches, so it starts with an old result."""
    return [r for r in rows if r["recv"] - rows[0]["recv"] >= s]


def distinct(rows):
    out = []
    for r in rows:
        if num(r["age_ms"]) is not None and r["seq"] is not None:
            if not out or (r["instance"], r["epoch"], r["seq"]) != (out[-1]["instance"], out[-1]["epoch"], out[-1]["seq"]):
                out.append(r)
    return out


def frame_gaps(rows):
    """Time between the pictures of consecutive processed frames, however late each result arrived."""
    frames, gaps, restarts = distinct(rows), [], 0
    for a, b in zip(frames, frames[1:]):
        if (a["instance"], a["epoch"]) != (b["instance"], b["epoch"]):
            restarts += 1
            continue
        if num(a.get("capture_ns")) is not None and num(b.get("capture_ns")) is not None:
            gaps.append((b["capture_ns"] - a["capture_ns"]) / 1e6)
        else:
            gaps.append((b["recv"] - a["recv"]) * 1000 - b["age_ms"] + a["age_ms"])
    return dict(frames=len(frames), restarts=restarts, median_ms=pct(gaps, .5), p95_ms=pct(gaps, .95),
                max_ms=max(gaps) if gaps else None, over_300_ms=sum(g > GAP_MS for g in gaps))


def follow(rows):
    """How well the detector holds on to the selected person who stays in the picture. A miss is a
    frame without them while the camera still follows them; one longer than the camera tolerates is a
    loss, which costs the operator a click. Two misses in a row matter with re-ID: the camera
    then checks who came back before it turns again."""
    frames, runs, losses, longest, followed = distinct(rows), {}, 0, None, 0
    start = previous = None                             # last frame that showed the person; the frame before
    run = 0                                             # misses since then
    skipped = 0
    serial_ok = bool(frames) and all(type(r.get("publication")) is int for r in frames)

    def taken(r):
        return r["capture_ns"] / 1e6 if num(r.get("capture_ns")) is not None else r["recv"] * 1000 - r["age_ms"]

    def close(end):
        nonlocal run, longest
        if run:
            runs[str(run)] = runs.get(str(run), 0) + 1
            if start is not None:
                longest = max(longest or 0., taken(end) - taken(start))
        run = 0
    for r in frames:
        if previous is not None:
            changed = any(r.get(k) != previous.get(k) for k in ("instance", "epoch"))
            gap = False
            if changed:
                serial_ok = False  # Cannot infer continuity across a restart.
            elif serial_ok:
                delta = r["publication"] - previous["publication"]
                if delta <= 0:
                    serial_ok = False
                gap = delta != 1
                skipped += max(0, delta - 1)
            if changed or gap or r.get("target") != previous.get("target"):
                close(previous)
                start = previous = None
        if r.get("target") is None or r.get("asks"):
            if previous is not None and previous.get("target") is not None and not previous.get("asks"):
                losses += 1
                close(r)
            start = None
        else:
            followed += 1
            if r["target_seen"]:
                close(r)
                start = r
            else:
                run += 1
        previous = r
    if previous is not None:
        close(previous)
    missed = sum(int(k) * n for k, n in runs.items())
    ages = [r["age_ms"] for r in frames]
    return dict(monitor_skipped=skipped if serial_ok else None,
                followed=followed, missed=missed, missed_pct=100 * missed / followed if followed else None,
                misses_in_a_row=runs, longest_missed_ms=longest, losses=losses,
                result_age_ms=dict(median=pct(ages, .5), p95=pct(ages, .95), max=max(ages) if ages else None))


def click_age(rows, round_trips_ms):
    """Age of the clicked picture on arrival at the camera, for a click at the worst moment: just
    before the page gets its next result. The round trip covers the way here and the way back."""
    frames, rtt = distinct(rows), statistics.median(round_trips_ms) if round_trips_ms else 0.
    ages = [a["age_ms"] + (b["recv"] - a["recv"]) * 1000 + rtt for a, b in zip(frames, frames[1:])]
    return dict(clicks=len(ages), round_trip_ms=rtt, median_ms=pct(ages, .5), p95_ms=pct(ages, .95),
                max_ms=max(ages) if ages else None, over_700_ms=sum(a > CLICK_MS for a in ages))


def refuse_near_a_vehicle(state):
    t = state.get("transmit") or {}
    if t.get("request", "off") != "off" or any((v or {}).get("alive") for v in (t.get("listeners") or {}).values()):
        raise SystemExit("REFUSED: a sender for vehicle commands is running or requested. Stop it first. Bench only.")
    for p in Path("/proc").glob("[0-9]*/cmdline"):      # the booth bridge does not register with the camera
        try:
            if any(Path(a).name == "booth_yaw_bridge.py" for a in p.read_bytes().decode(errors="replace").split("\0")):
                raise SystemExit("REFUSED: booth_yaw_bridge.py is running. Stop it first. Bench only.")
        except OSError:
            continue


def last_json(path):
    for line in reversed(Path(path).read_text(errors="replace").splitlines()):
        try:
            v = json.loads(line)
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    return None


def stop_workload(proc):
    """Ctrl+C first: the VIO feeder then writes its summary."""
    for sig, wait_s in ((signal.SIGINT, 20), (signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        if proc.poll() is not None:
            return
        proc.send_signal(sig)
        try:
            proc.wait(wait_s)
        except subprocess.TimeoutExpired:
            pass


def memory_free_mb():
    try:
        return next(int(l.split()[1]) // 1024 for l in Path("/proc/meminfo").read_text().splitlines() if l.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return None


def run(base, label, seconds, out, command=None, interval=1.):
    refuse_near_a_vehicle(get(base))
    out, events, stop, free = Path(out), [], threading.Event(), []
    if out.exists():
        raise SystemExit(f"REFUSED: {out} exists; choose a new directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    log = out.parent / (out.name + ".workload.log")
    watcher = threading.Thread(target=watch, args=(base, stop, events), daemon=True)
    watcher.start()
    work = dict(command=command, exit=None, covered_s=None, result=None) if command else None
    started = time.monotonic()
    with open(log, "w") if command else open("/dev/null", "w") as fh:
        proc = subprocess.Popen(command, stdout=fh, stderr=subprocess.STDOUT) if command else None

        def each(row):
            free.append(memory_free_mb())
            if proc is None or work["exit"] is not None:
                return
            if proc.poll() is not None:
                work.update(exit=proc.returncode, covered_s=time.monotonic() - started)
            elif (num(row.get("vcgencmd_temp_c")) or 0) >= HOT_C:
                proc.send_signal(signal.SIGINT)
                work.update(exit=f"stopped at {row['vcgencmd_temp_c']} C", covered_s=time.monotonic() - started)
        try:
            soak = oak_soak.run(base, seconds / 60, interval, out, hold=False, on_sample=each)
        finally:
            stop.set()
            if proc is not None:
                if work["exit"] is None:
                    work.update(exit="stopped at the end of the run" if proc.poll() is None else proc.returncode,
                                covered_s=time.monotonic() - started)
                stop_workload(proc)
    watcher.join(1)
    if work:
        log.rename(out / "workload.log")
        work["result"] = last_json(out / "workload.log")
    events = settled(events)
    (out / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in events))
    reid = [r["reid_ms"] for r in events if num(r["reid_ms"]) is not None]
    frames = distinct(events)
    seen = dict(duration_s=round(frames[-1]["recv"] - frames[0]["recv"], 2) if frames else 0,
                with_person=sum(bool(r.get("person")) for r in frames),
                with_selection=sum(bool(r.get("selected")) for r in frames),
                four_crops=sum(r.get("crops") == 4 for r in frames), follow=follow(events))
    result = dict(label=label, seconds=seconds, observed=seen, soak=soak, frame_gaps=frame_gaps(events), workload=work,
                  reid_ms=pct(reid, .5), memory_free_min_mb=min((f for f in free if f is not None), default=None))
    (out / "load.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def click(base, seconds, out=None):
    rows, stop, rtt, end = [], threading.Event(), [], time.monotonic() + seconds
    threading.Thread(target=watch, args=(base, stop, rows), daemon=True).start()
    while time.monotonic() < end:
        t = time.monotonic()
        try:
            get(base)
            rtt.append((time.monotonic() - t) * 1000)
        except (OSError, ValueError):
            pass
        time.sleep(.5)
    stop.set()
    usable = settled(rows)
    result = dict(base=base, seconds=seconds, rtt_samples=len(rtt),
                  observed_s=round(usable[-1]["recv"]-usable[0]["recv"],2) if usable else 0,
                  **click_age(usable, rtt))
    if out:
        Path(out).write_text(json.dumps(result, indent=1) + "\n")
    return result


def report(dirs):
    f = lambda v, d=0: "unknown" if num(v) is None else f"{v:.{d}f}"
    lines = ["| Run | Frames/s | Gaps over 0.3 s | Longest gap ms | Result age ms, median / p95 | CPU % of all cores | Peak °C | Throttled | Free memory MB | Re-ID ms | Second workload |",
             "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|"]
    for d in dirs:
        r = json.loads((Path(d) / "load.json").read_text())
        s, g, w = r["soak"], r["frame_gaps"], r["workload"]
        local = s.get("local") or {}
        cores = [c["time_weighted_mean"] for c in (local.get("cpu_busy_percent") or {}).get("per_core", {}).values()]
        thr = local.get("throttle") or {}
        flags = "unknown" if not thr.get("known_samples") else ", ".join(
            [k for k, v in thr["now_flags"].items() if v["samples"]] + thr["past_flags_newly_set_during_run"]) or "no"
        extra = "none"
        if w:
            res = w["result"] or {}
            c, delay = res.get("counts") or {}, res.get("delay_ms") or {}
            extra = (f"{c.get('states')}/{c.get('pairs_sent')} poses, {f(delay.get('p95'))} ms p95, {c.get('frames_dropped_by_runner')} dropped"
                     if c else "no result line, see workload.log")
            if w["covered_s"] is not None and w["covered_s"] < .9 * r["seconds"]:
                extra += f"; ended after {w['covered_s']:.0f} of {r['seconds']:.0f} s"
            if w["exit"] not in (0, "stopped at the end of the run"):
                extra += f"; exit: {w['exit']}"
        age = s.get("state_age_ms") or {}
        lines.append(f"| {r['label']} | {f((s.get('processed_fps') or {}).get('value'), 1)} | {g['over_300_ms']} | {f(g['max_ms'])} | "
                     f"{f(age.get('median'))} / {f(age.get('p95'))} | {f(statistics.mean(cores) if cores else None)} | "
                     f"{f((local.get('vcgencmd_temp_c') or {}).get('max'), 1)} | {flags} | {f(r['memory_free_min_mb'])} | {f(r['reid_ms'])} | {extra} |")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--base", default="http://127.0.0.1:8098"); r.add_argument("--label", required=True)
    r.add_argument("--seconds", type=float, default=180); r.add_argument("--out", required=True); r.add_argument("command", nargs="*")
    c = sub.add_parser("click"); c.add_argument("--base", required=True); c.add_argument("--seconds", type=float, default=60); c.add_argument("--out")
    t = sub.add_parser("report"); t.add_argument("dirs", nargs="+")
    a = p.parse_args(argv)
    if a.cmd == "run":
        run(a.base.rstrip("/"), a.label, a.seconds, a.out, a.command or None)
        print(report([a.out]))
    elif a.cmd == "click":
        print(json.dumps(click(a.base.rstrip("/"), a.seconds, a.out), indent=1))
    else:
        print(report(a.dirs))


if __name__ == "__main__":
    sys.exit(main())
