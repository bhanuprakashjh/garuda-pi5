"""After a genuine loss the camera may point at the likely person, but only an operator resumes.

Continuous tracking and a short flicker need nobody. The track ID is deliberately not part of
the rule: a lookalike on the original ID is as wrong as a lookalike on a new one."""
import numpy as np
import pytest

from mono_identity import IdentityOwner, TrackOwner

ME, STRANGER = [1.0, 0.0], [0.0, 1.0]


def alike(s):
    return [s, float(np.sqrt(1 - s * s))]


def person(tid, emb=ME, conf=0.9, x=10):
    return dict(id=tid, box=(x, 0, 60, 120), emb=emb, crop_ok=True, conf=conf)


def run(o, t, frames, *people):
    """Feed the same people for some frames at 15 fps. Returns (next time, last decision)."""
    for _ in range(frames):
        d = o.update(t, list(people))
        t += 1 / 15
    return t, d


def tracking(owner=None):
    o = owner or IdentityOwner()
    o.select(7, 0.0)
    t, d = run(o, 0.0, 15, person(7))
    assert d["confirmed"] and not d["needs_operator"]
    return o, t


# ---- nobody is asked while the person stays in view, or flickers briefly ---------------------
def test_continuous_tracking_never_asks_the_operator():
    o, t = tracking()
    for _ in range(300):
        d = o.update(t, [person(7), person(8, STRANGER, x=300)])
        t += 1 / 15
        assert d["confirmed"] and not d["needs_operator"] and d["proposal"] is None


@pytest.mark.parametrize("missing", [1, 2, 3])
def test_a_brief_flicker_on_the_same_track_recovers_by_itself(missing):
    o, t = tracking()
    t, d = run(o, t, missing, *[])
    assert not d["confirmed"] and not d["needs_operator"]
    t, d = run(o, t, 8, person(7))
    assert d["confirmed"] and d["target"] == 7 and d["proposal"] is None


@pytest.mark.parametrize("missing", [5, 6, 8])
def test_a_third_of_a_second_out_of_sight_is_already_a_loss(missing):
    o, t = tracking()
    t, _ = run(o, t, missing)
    assert not run(o, t, 60, person(7))[1]["confirmed"]


def test_short_low_confidence_and_missing_crop_dips_recover_by_themselves():
    for weak in (person(7, conf=0.42), person(7, None)):
        o, t = tracking()
        t, d = run(o, t, 8, weak)
        assert not d["confirmed"] and not d["needs_operator"]
        t, d = run(o, t, 8, person(7))
        assert d["confirmed"]


def test_a_person_who_never_leaves_view_is_not_asked_about_however_noisy_the_detector():
    for rate in (0.1, 0.2, 0.3):
        for seed in range(10):
            rng = np.random.default_rng(seed)
            o, t = tracking()
            for _ in range(900):                            # one minute
                p = person(7, None if rng.random() < 0.05 else ME, 0.42 if rng.random() < rate else 0.9)
                t, d = run(o, t, 1, p)
                assert not d["needs_operator"], (rate, seed, o.lost)


# ---- a genuine loss waits for the operator, whatever the track ID is --------------------------
@pytest.mark.parametrize("tid", [7, 9])
@pytest.mark.parametrize("look", [ME, alike(0.95)])
def test_after_a_loss_a_matching_person_is_only_proposed(tid, look):
    o, t = tracking()
    t, d = run(o, t, 15)
    assert d["needs_operator"] and d["proposal"] is None
    for i in range(300):
        d = o.update(t + i / 15, [person(tid, look)])
        assert not d["confirmed"] and d["target"] == 7 and d["needs_operator"] and o.binds == 0
    assert d["state"] == "proposed" and d["proposal"] == tid and d["rebound_from"] is None


def test_a_loss_during_skipped_frames_counts_as_a_loss():
    o, t = tracking()
    d = o.update(t + 2.0, [person(7)])
    assert d["needs_operator"] and not d["confirmed"]
    assert not run(o, t + 2.1, 60, person(7))[1]["confirmed"]


def test_a_new_track_id_needs_the_operator_even_after_a_brief_gap():
    o, t = tracking()
    t, _ = run(o, t, 2)
    for i in range(60):
        d = o.update(t + i / 15, [person(9)])
        assert not d["confirmed"] and d["target"] == 7
    assert d["state"] == "proposed" and d["proposal"] == 9


def test_a_track_that_stopped_looking_like_the_person_needs_the_operator():
    o, t = tracking()
    t, _ = run(o, t, 6, person(7, STRANGER))
    t, d = run(o, t, 60, person(7))
    assert not d["confirmed"] and d["needs_operator"] and d["proposal"] == 7


def test_someone_else_on_the_track_during_a_flicker_needs_the_operator():
    o, t = tracking()
    t, _ = run(o, t, 3)
    t, d = run(o, t, 6, person(7, STRANGER))
    assert d["needs_operator"] and 7 not in o.rejected
    assert not run(o, t, 60, person(7))[1]["confirmed"]


def test_asking_the_operator_does_not_delay_rejecting_a_stranger():
    rejected = {}
    for mode in ("auto", "operator"):
        o, t = tracking(IdentityOwner(recovery=mode))
        t, _ = run(o, t, 4)
        n = 0
        while 7 not in o.rejected:
            t, _ = run(o, t, 1, person(7, STRANGER))
            n += 1
        rejected[mode] = n
    assert rejected["auto"] == rejected["operator"]


def test_one_odd_reading_is_held_but_does_not_need_the_operator():
    o, t = tracking()
    t, d = run(o, t, 2, person(7, STRANGER))
    assert not d["confirmed"] and not d["needs_operator"]
    assert run(o, t, 1, person(7))[1]["confirmed"]


def test_a_long_unverifiable_sighting_needs_the_operator():
    o, t = tracking()
    t, d = run(o, t, 60, person(7, conf=0.42))              # 4 s of a weak box: anyone could be in it
    assert d["needs_operator"]
    assert not run(o, t, 60, person(7))[1]["confirmed"]


def test_the_operator_confirms_the_same_id_or_a_new_one_and_tracking_resumes_at_once():
    for tid in (7, 9):
        o, t = tracking()
        t, _ = run(o, t, 15)
        t, d = run(o, t, 10, person(tid))
        assert d["proposal"] == tid
        o.select(tid, t)
        t, d = run(o, t, 1, person(tid))
        assert d["confirmed"] and d["target"] == tid and not d["needs_operator"] and d["proposal"] is None


def test_a_click_survives_one_missed_frame_but_not_a_loss():
    o = IdentityOwner()
    o.select(7, 0.0)
    d = o.update(0.0, [])
    assert not d["confirmed"] and not d["needs_operator"]
    assert o.update(0.1, [person(7)])["confirmed"]
    o.select(7, 1.0)
    assert o.update(1.0, [person(7, None)])["needs_operator"]       # no picture of who was clicked
    o.select(7, 2.0)
    assert not o.update(2.4, [person(7)])["confirmed"]


# ---- similar people ---------------------------------------------------------------------------
def test_similar_people_are_all_named_and_nobody_is_proposed():
    for tid in (7, 9):
        o, t = tracking()
        t, _ = run(o, t, 15)
        t, d = run(o, t, 30, person(tid), person(10, alike(0.97), x=300), person(11, STRANGER, x=600))
        assert d["state"] == "ambiguous" and d["needs_operator"] and d["proposal"] is None
        assert sorted(d["similar"]) == sorted([tid, 10])


def test_a_tie_is_not_settled_by_one_of_them_leaving():
    o, t = tracking()
    t, _ = run(o, t, 3)                                     # brief gap: alone, this would recover
    t, d = run(o, t, 3, person(7), person(9, alike(0.97), x=300))
    assert sorted(d["similar"]) == [7, 9]
    for left in (person(7), person(9, alike(0.97), x=300)):
        t, d = run(o, t, 60, left)
        assert not d["confirmed"] and d["target"] == 7 and d["similar"] == []


# ---- proposals are only ever about now ---------------------------------------------------------
def proposed():
    o, t = tracking()
    t, _ = run(o, t, 15)
    t, d = run(o, t, 10, person(9))
    assert d["proposal"] == 9
    return o, t


@pytest.mark.parametrize("change", [
    [person(9, STRANGER)], [person(9, alike(0.7))], [person(10, ME, x=300)],
    [person(9), person(10, alike(0.97), x=300)], [person(9), person(10, None, x=300)],
    [person(7, STRANGER), person(9, alike(0.7), x=300)]])
def test_a_proposal_is_cancelled_in_the_frame_that_stops_supporting_it(change):
    o, t = proposed()
    d = o.update(t, change)
    assert d["proposal"] is None and not d["confirmed"]


def test_a_stranger_on_the_old_track_does_not_hide_the_proposed_person():
    o, t = proposed()
    for i in range(60):
        d = o.update(t + i / 15, [person(7, STRANGER, x=300), person(9)])
        assert d["proposal"] == 9 and not d["confirmed"]


@pytest.mark.parametrize("others", [[], [person(10, STRANGER, x=300)], [person(7, STRANGER, x=300)]])
def test_a_missed_detection_keeps_the_question_only_briefly(others):
    o, t = proposed()
    t, d = run(o, t, 2, *others)
    assert d["proposal"] == 9 and d["state"] == "proposed" and d["needs_operator"] and not d["confirmed"]
    back = o.update(t, [person(9), *others])
    assert back["proposal"] == 9 and not back["confirmed"]              # still a question, never an answer
    t, d = run(o, t + 1 / 15, 4, *others)
    assert d["proposal"] is None and not d["confirmed"]


def test_the_question_stays_through_scattered_missed_detections():
    o, t = proposed()
    for i in range(150):
        d = o.update(t + i / 15, [] if i % 7 in (2, 3) else [person(9)])
        assert d["proposal"] == 9 and not d["confirmed"]


def test_an_unreadable_moment_keeps_the_proposal_only_briefly():
    for weak in (person(9, None), person(9, conf=0.42)):
        o, t = proposed()
        t, d = run(o, t, 2, weak)
        assert d["proposal"] == 9 and d["state"] == "proposed"
        t, d = run(o, t, 3, weak)
        assert d["proposal"] is None and not d["confirmed"]


def test_a_flickering_candidate_does_not_blink():
    o, t = proposed()
    for i in range(60):
        d = o.update(t + i / 15, [person(9, conf=0.42 if i % 4 == 0 else 0.9)])
        assert d["proposal"] == 9


def test_a_proposal_ends_with_the_memory_and_with_a_new_selection():
    o, t = proposed()
    assert o.update(t + 31, [person(9)])["state"] == "expired"
    assert o.update(t + 31.1, [person(9)])["proposal"] is None
    o, t = proposed()
    o.select(12, t)
    d = o.update(t, [person(12, STRANGER), person(9)])
    assert d["target"] == 12 and d["confirmed"] and d["proposal"] is None


# ---- modes ------------------------------------------------------------------------------------
def test_operator_is_the_default_and_automatic_recovery_must_be_asked_for():
    assert IdentityOwner().summary(0.0)["recovery"] == "operator"
    with pytest.raises(ValueError):
        IdentityOwner(recovery="yes")
    for tid in (7, 9):
        o, t = tracking(IdentityOwner(recovery="auto"))
        t, _ = run(o, t, 15)
        t, d = run(o, t, 10, person(tid))
        assert d["confirmed"] and d["target"] == tid and d["recovery"] == "auto"
        assert not d["needs_operator"] and d["proposal"] is None


# ---- no appearance model: the same loss rule, on the track alone ---------------------------------
def test_without_reid_an_unbroken_or_briefly_flickering_track_is_followed():
    o = TrackOwner()
    o.select(7, 0.0)
    t, d = run(o, 0.0, 30, person(7, None))
    assert d["confirmed"] and d["state"] == "tracking" and d["basis"] == "track"
    t, d = run(o, t, 3)
    assert not d["confirmed"] and not d["needs_operator"]
    assert run(o, t, 1, person(7, None))[1]["confirmed"]


@pytest.mark.parametrize("tid", [7, 9])
def test_without_reid_a_loss_needs_the_operator_even_on_the_same_id(tid):
    o = TrackOwner()
    o.select(7, 0.0)
    t, _ = run(o, 0.0, 30, person(7, None))
    t, d = run(o, t, 9)
    assert d["needs_operator"]
    t, d = run(o, t, 60, person(tid, None))
    assert not d["confirmed"] and d["target"] == 7 and d["needs_operator"]
    o.select(tid, t)
    assert run(o, t, 1, person(tid, None))[1]["confirmed"]


def test_without_reid_skipped_frames_count_as_a_loss():
    o = TrackOwner()
    o.select(7, 0.0)
    t, _ = run(o, 0.0, 5, person(7, None))
    assert not o.update(t + 0.6, [person(7, None)])["confirmed"]


def test_both_owners_report_the_same_fields():
    a, b = IdentityOwner().summary(0.0), TrackOwner().summary(0.0)
    assert set(a) == set(b) and a["target"] is None and b["target"] is None and not b["confirmed"]
    assert a["basis"] == "appearance" and b["basis"] == "track"
