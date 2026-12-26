"""Use only the extracted kit. Inject synthetic data at the monitor's input.
The health fields are fixtures. No hardware, no network, no commands."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "Pi"))
import session

rec = session.load


def sample(i, miss=False, target=7, asks=False, frame_stride=1):
    now = i / 15
    state = dict(
        age_ms=100,
        frame=dict(seq=i * frame_stride, epoch="a:0", capture_host_ns=1_000_000_000 + round(now * 1e9)),
        stats=dict(
            instance="p",
            inferences=i,
            publication=i,
            identity=dict(
                target=target, confirmed=not miss and target is not None and not asks, needs_operator=asks
            ),
        ),
        tracks=[dict(id=7, label="person", coasting=miss)],
    )
    return rec.observed(state, now)


def review(rows):
    f = rec.follow(rows)
    g = rec.frame_gaps(rows)
    data = dict(
        seconds=180,
        memory_free_min_mb=2000,
        observed=dict(
            duration_s=rows[-1]["recv"] - rows[0]["recv"],
            with_person=sum(r["person"] for r in rows),
            with_selection=sum(r["selected"] for r in rows),
            four_crops=0,
            follow=f,
        ),
        frame_gaps=g,
        soak=dict(
            process_instances_seen=1,
            sample_errors=0,
            processed_fps=dict(value=15.0, inferences_completed=rows[-1]["done"] - rows[0]["done"]),
            state_age_ms=dict(p95=135.0),
            local=dict(
                throttle=dict(
                    known_samples=180,
                    unknown_samples=0,
                    samples_with_any_now_flag=0,
                    past_flags_newly_set_during_run=[],
                ),
                vcgencmd_temp_c=dict(max=70.0),
                cpu_busy_percent=dict(per_core={"0": dict(time_weighted_mean=45.0)}),
            ),
        ),
    )
    rpt = session.extract("1A", data)
    return {
        "received": len(rows),
        "inference_span": rows[-1]["done"] - rows[0]["done"] + 1,
        "longest_gap_ms": round(g["max_ms"], 2),
        "followed": f["followed"],
        "miss_pct": rpt["metrics"]["missed_pct"],
        "repeated": rpt["metrics"]["double_misses"],
        "losses": f["losses"],
        "flags": rpt["review"],
    }


def scenarios():
    truth = [sample(i, i % 10 == 5) for i in range(1, 2701)]
    singles = [sample(i, i in (121, 123)) for i in range(1, 2701)]
    return dict(
        control=review(truth),
        omitted_misses=review([r for r in truth if r["target_seen"]]),
        isolated_misses=review(singles),
        omitted_success=review([r for r in singles if r["done"] != 122]),
        one_frame_of_selection=review([sample(i, target=7 if i == 1 else None) for i in range(1, 2701)]),
        normal_capture_skips=review([sample(i, frame_stride=2) for i in range(1, 2701)]),
    )


if __name__ == "__main__":
    cases = scenarios()
    assert cases["control"]["miss_pct"] == 10.0
    assert cases["normal_capture_skips"]["flags"] == []
    assert cases["isolated_misses"]["repeated"] == 0
    for k in ("omitted_misses", "omitted_success"):
        assert "incomplete_event_stream" in cases[k]["flags"]
        assert cases[k]["miss_pct"] is None and cases[k]["repeated"] is None
    assert "partial_target_coverage" in cases["one_frame_of_selection"]["flags"]
    assert cases["one_frame_of_selection"]["miss_pct"] is None
    print(json.dumps(cases, indent=2))
