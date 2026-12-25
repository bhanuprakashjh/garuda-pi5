"""Identity owner: one selected person across track-ID changes, failing closed."""
import numpy as np
import mono_identity


def IdentityOwner():
    """These tests cover the evidence rules, in the mode where the evidence alone decides.
    What the default mode adds is in test_operator_confirmation.py."""
    return mono_identity.IdentityOwner(recovery="auto")


rng=np.random.default_rng(3)
def person(seed):
    # A view of one person: the same direction plus pose/lighting noise (cosine about 0.96 between views).
    base=np.random.default_rng(seed).normal(size=512);return lambda:base+0.3*rng.normal(size=512)
ME,OTHER,TWIN=person(1),person(2),None
def p(tid,emb,pos=None):return {'id':tid,'emb':emb,'pos':pos}
def locked(owner=None,frames=40):
    o=owner or IdentityOwner();o.select(7,0.)
    for n in range(frames):o.update(n/15,[p(7,ME())])
    return o

def test_gallery_collects_different_views_only_while_the_person_is_visible():
    o=locked();assert 1<=len(o.gallery)<=o.gallery_cap and o.summary(3.)['state']=='tracking' and o.summary(3.)['target']==7
    n=len(o.gallery);o.update(3.,[p(9,ME())]);assert len(o.gallery)==n                    # nothing is learned from a candidate

def test_same_person_under_a_new_id_is_bound_after_confirmation_and_announced():
    o=locked();t=40/15;out=[]
    for n in range(8):out.append(o.update(t+n/15,[p(9,ME())]))
    assert [d['state'] for d in out[:3]]==['confirming']*3 and out[2]['target']==7       # not on the first frames
    done=next(d for d in out if d['target']==9)
    assert done['rebound_from']==7 and done['state']=='tracking' and done['rebound_score']>=.8 and o.binds==1
    assert o.update(t+4.,[p(9,ME())])['rebound_from'] is None                               # the announcement expires

def test_a_different_person_is_never_bound():
    o=locked()
    for n in range(60):d=o.update(40/15+n/15,[p(9,OTHER())])
    assert d['target']==7 and d['state']=='searching' and o.binds==0

def test_someone_visible_with_the_selected_person_can_never_become_them():
    o=IdentityOwner();o.select(7,0.)
    for n in range(40):o.update(n/15,[p(7,ME()),p(8,ME())])                                 # 8 even looks identical
    for n in range(60):d=o.update(40/15+n/15,[p(8,ME())])
    assert d['target']==7 and o.binds==0

def test_two_similar_candidates_mean_hold():
    o=locked()
    for n in range(60):d=o.update(40/15+n/15,[p(9,ME()),p(10,ME())])
    assert d['target']==7 and d['state']=='ambiguous' and o.binds==0

def test_missing_embedding_refuses_and_memory_expires():
    o=locked()
    for n in range(30):d=o.update(40/15+n/15,[p(9,None)])
    assert d['target']==7 and d['state']=='searching' and o.binds==0
    d=o.update(40/15+31.,[p(9,ME())]);assert d['state']=='expired' and d['target']==7
    fresh=IdentityOwner();fresh.select(7,0.);assert fresh.update(.1,[p(9,ME())])['state'] in ('expired','no_reference')

def test_position_gate_rejects_a_look_alike_too_far_away_and_unknown_position_does_not_block():
    o=IdentityOwner();o.select(7,0.)
    for n in range(40):o.update(n/15,[p(7,ME(),pos=(0.,2.))])
    for n in range(20):d=o.update(40/15+n/15,[p(9,ME(),pos=(0.,9.))])                       # 7 m away within a second
    assert d['target']==7 and 'too far' in d['reason']
    for n in range(20):d=o.update(4.+n/15,[p(9,ME(),pos=None)])
    assert d['target']==9

def test_a_new_selection_starts_from_nothing_and_release_clears():
    o=locked();o.select(11,5.);assert o.gallery==[] and o.excluded==set() and o.tid==11
    o.release();assert o.update(6.,[p(11,ME())])=={'target':None,'confirmed':False,'state':'idle','reason':'','gallery':0,'binds':0,'candidate':None,'rebound_from':None,'rebound_score':None,
        'recovery':'auto','basis':'appearance','needs_operator':False,'proposal':None,'similar':[]}

def test_candidate_must_win_consecutively():
    o=locked();t=40/15
    o.update(t,[p(9,ME())]);o.update(t+.07,[p(9,ME())]);o.update(t+.14,[p(9,OTHER())])    # interrupted
    d=o.update(t+.2,[p(9,ME())]);assert d['target']==7


# ---- a track ID is not an identity (astra-0062 finding 3) -----------------------------------
def test_reviewers_reproduction_same_id_with_an_unrelated_appearance_is_not_accepted_or_learned():
    o=IdentityOwner();o.select(7,0.);o.update(0.,[p(7,[1.,0.])]);o.update(.5,[])
    d=o.update(1.,[p(7,[0.,1.])])
    assert d['confirmed'] is False and d['state']!='tracking' and len(o.gallery)==1 and o.score([0.,1.])<.1

def test_a_different_person_reusing_the_same_id_after_time_passes_without_updates_is_held_then_rejected():
    o=locked();n=len(o.gallery);t=40/15
    out=[o.update(t+.4+k/15,[p(7,OTHER())]) for k in range(40)]          # 0.4 s unseen, then the ID returns on someone else
    assert all(d['confirmed'] is False for d in out) and out[0]['state']=='verifying'
    assert out[-1]['state']=='searching' and 7 in o.rejected and len(o.gallery)==n and o.binds==0
    # The real person, appearing under a new ID afterwards, is still recognised.
    more=[o.update(t+4+k/15,[p(7,OTHER()),p(9,ME())]) for k in range(10)]
    assert more[-1]['target']==9 and more[-1]['confirmed'] is True and o.binds==1

def test_the_same_person_returning_under_the_same_id_is_verified_not_assumed():
    o=locked();t=40/15
    out=[o.update(t+.5+k/15,[p(7,ME())]) for k in range(10)]
    assert out[0]['confirmed'] is False and out[0]['state']=='verifying'                 # not on trust
    assert out[-1]['confirmed'] is True and out[-1]['state']=='tracking' and o.binds==0 and out[-1]['rebound_from'] is None

def test_one_skipped_update_does_not_break_a_confirmed_lock():
    o=locked();t=40/15
    d=o.update(t+2/15,[p(7,ME())]);assert d['confirmed'] is True and d['state']=='tracking'

def test_an_id_switch_between_overlapping_people_is_caught_and_never_learned():
    o=locked();n=len(o.gallery);t=40/15
    out=[o.update(t+k/15,[p(7,OTHER())]) for k in range(60)]                              # continuously visible, other person's look
    assert out[0]['confirmed'] is False and out[0]['state']=='tracking'                  # an odd frame is held, the lock not yet given up
    assert all(d['confirmed'] is False for d in out[4:]) and len(o.gallery)==n and 7 in o.rejected
    assert o.score(OTHER())<.3

def test_missing_embedding_on_return_never_confirms():
    o=locked();t=40/15
    out=[o.update(t+.5+k/15,[p(7,None)]) for k in range(60)]
    assert all(d['confirmed'] is False for d in out) and o.binds==0

def test_an_incompatible_view_is_never_added_even_while_confirmed():
    o=locked();n=len(o.gallery)
    o.update(40/15,[p(7,OTHER())]);assert len(o.gallery)==n

def test_learning_needs_a_compatible_view_not_merely_a_different_one():
    o=IdentityOwner();o.select(7,0.);o.update(0.,[p(7,[1.,0.,0.])])
    o.update(.07,[p(7,[.6,.8,0.])])                                   # cosine 0.60: not contradictory, but below learn_min
    assert len(o.gallery)==1 and o.summary(.07)['confirmed'] is True
    o.update(.14,[p(7,[.7,.7141,0.])])                                # cosine 0.70: compatible and new -> kept
    assert len(o.gallery)==2
    o.update(.21,[p(7,[.99,.14,0.])])                                 # cosine 0.99: nothing new -> not kept
    assert len(o.gallery)==2


# ---- frames that are processed with nobody in them (astra-0063) ----------------------------
def test_reviewers_sequence_a_wrong_person_on_the_old_id_does_not_block_the_right_one_for_ever():
    o=IdentityOwner();o.select(7,0.);o.update(0.,[p(7,[1.,0.])])
    assert o.update(.1,[])['confirmed'] is False                               # a real processed frame with nobody in it
    out=[o.update(.1+.1*k,[p(7,[0.,1.]),p(9,[1.,0.])]) for k in range(1,51)]
    assert all(d['target']==7 and d['confirmed'] is False for d in out[:10])   # held while the old ID is in doubt
    assert 7 in o.rejected and out[-1]['target']==9 and out[-1]['confirmed'] is True and o.binds==1
    assert len(o.gallery)>=1 and o.score([0.,1.])<.1                           # the wrong look was never learned

def test_the_same_person_returning_on_the_same_id_after_empty_frames_is_verified_then_confirmed():
    o=locked();t=40/15
    for k in range(8):assert o.update(t+k/15,[])['confirmed'] is False         # 0.5 s of processed frames without them
    out=[o.update(t+8/15+k/15,[p(7,ME())]) for k in range(10)]
    assert out[0]['confirmed'] is False and out[0]['state']=='verifying'
    assert out[-1]['confirmed'] is True and out[-1]['state']=='tracking' and o.binds==0 and 7 not in o.rejected

def test_one_processed_frame_with_nobody_in_it_does_not_break_a_confirmed_lock():
    o=locked();t=40/15
    assert o.update(t,[])['confirmed'] is False
    d=o.update(t+1/15,[p(7,ME())]);assert d['confirmed'] is True and d['state']=='tracking'

def test_verification_clock_runs_only_while_the_track_is_seen_and_is_not_restarted_by_gaps():
    o=locked();t=40/15+1.0
    # A wrong person flickers on the old ID: seen for 3 frames, gone for 3, again and again.
    seen=0.;k=0;d=None
    while 7 not in o.rejected and k<400:
        present=(k//3)%2==0
        d=o.update(t+k/15,[p(7,OTHER())] if present else []);k+=1
    assert 7 in o.rejected and d['confirmed'] is False and k/15<8             # rejected despite the gaps, in bounded time
    fresh=locked();out=[fresh.update(t+k/15,[p(7,None)]) for k in range(60)]   # no evidence at all: hold, never confirm
    assert all(x['confirmed'] is False for x in out)

def test_long_absence_then_genuine_return_is_not_rejected_by_an_old_clock():
    o=locked();t=40/15
    o.update(t+.5,[p(7,None)])                                                  # one unverifiable sighting
    for k in range(60):o.update(t+.6+k/15,[])                                   # gone for 4 s
    out=[o.update(t+5+k/15,[p(7,ME())]) for k in range(10)]
    assert 7 not in o.rejected and out[-1]['confirmed'] is True


def test_one_contradictory_frame_is_held_but_does_not_lose_the_selection():
    o=locked();t=40/15
    d=o.update(t,[p(7,OTHER())]);assert d['confirmed'] is False and d['target']==7
    d=o.update(t+1/15,[p(7,ME())]);assert d['confirmed'] is True and d['state']=='tracking' and o.binds==0


def test_a_doubtful_or_unreadable_frame_does_not_rule_other_people_out():
    o=locked();t=40/15
    o.update(t,[p(7,OTHER()),p(9,ME())]);assert 9 not in o.excluded          # the lock itself looks wrong in this frame
    o.update(t+1/15,[p(7,None),p(10,ME())]);assert 10 not in o.excluded     # no reading for the lock in this frame
    o.update(t+2/15,[p(7,ME()),p(11,OTHER())]);assert 11 in o.excluded      # a trusted frame does rule the bystander out


def test_unscored_competitor_breaks_consecutive_rebind_and_manual_selection_wins():
    o = locked()
    for i in range(3):
        o.update((40+i)/15, [p(9, ME())])
    assert o.candidate is not None
    for i in range(43,103):
        d = o.update(i/15, [p(9, ME()), p(10, None)])
        assert d["state"] == "ambiguous" and not d["confirmed"] and d["candidate"] is None
    assert o.binds == 0 and not o.rejected
    assert not o.update(103/15, [p(9, ME()),p(10, OTHER())])["confirmed"]
    o.select(10, 7.)
    d = o.update(7., [p(10, OTHER()), p(9, None)])
    assert d["target"] == 10 and d["confirmed"] and d["rebound_from"] is None


def test_missing_competitor_cannot_reject_original_id_or_confirm_it_on_return():
    o = locked()
    for i in range(60):
        d = o.update(4+i/15, [p(7,ME()),p(9,None)])
        assert not d["confirmed"] and 7 not in o.rejected
    for i in range(10):
        d = o.update(8+i/15, [p(7,ME()),p(9,OTHER())])
    assert d["target"] == 7 and d["confirmed"]


def test_missing_selected_appearance_does_not_refresh_the_last_good_frame():
    o = locked()
    last = o.last_seen
    for i in range(40,50):
        assert not o.update(i/15,[p(7,None)])["confirmed"]
        assert o.last_seen == last
    assert not o.update(50/15,[p(7,ME())])["confirmed"]
    o.select(13, 4.)
    assert not o.update(4.,[p(13,None)])["confirmed"]
    assert not o.update(4.1,[p(13,OTHER())])["confirmed"] and not o.gallery


def test_known_bystander_can_be_unscored_during_rebind():
    o = locked()
    o.update(40/15, [p(7, ME()),p(8, OTHER())])
    for i in range(41,55):
        d = o.update(i/15,[p(9,ME()),p(8,None)])
    assert d["target"] == 9 and d["confirmed"] and d["binds"] == 1


def test_four_crop_rotation_finds_lowest_confidence_return_in_crowd():
    from types import SimpleNamespace
    from mono_identity import crop_order

    for size in (5, 6, 8):
        o = locked()
        tracks = [SimpleNamespace(track_id=i, conf=1 - i * 0.01) for i in range(10, 10 + size)]
        for n in range(14):
            chosen = {t.track_id for t in crop_order(tracks, o.tid, o)[:4]}
            people = []
            for t in tracks:
                tid = t.track_id
                emb = ME() if t == tracks[-1] else OTHER()
                people.append(
                    dict(
                        id=tid,
                        box=(tid * 80, 0, 50, 100),
                        deferred=tid not in chosen,
                        emb=emb if tid in chosen else None,
                    )
                )
            d = o.update(4 + n / 15, people)
            if d["confirmed"]:
                assert d["target"] in chosen and d["target"] == tracks[-1].track_id
                break
        assert d["confirmed"]


def test_deferred_crop_can_veto_but_never_confirm():
    o = locked()
    box = (0, 0, 40, 90)
    o.update(4.0, [dict(p(8, ME()), box=box), p(9, OTHER())])
    d = o.update(4.06, [dict(p(8, None), box=box, deferred=True), p(9, OTHER())])
    assert d["candidate"] is None and not d["confirmed"]
    d = o.update(4.12, [dict(p(8, None), box=box, deferred=True), p(9, ME())])
    assert d["state"] == "ambiguous"
    d = o.update(4.18, [dict(p(8, None), box=(80, 0, 40, 90), deferred=True), p(9, ME())])
    assert d["state"] == "ambiguous" and 8 not in o.recent


def test_one_dropped_vector_with_stable_isolated_box_never_refreshes_evidence():
    box = (0, 0, 40, 90)
    for changed in ({}, {"box": (50, 0, 40, 90)}, {"crop_ok": False}, {"emb": OTHER()}):
        o = locked()
        o.update(40 / 15, [dict(p(7, ME()), box=box)])
        absent = dict(p(7, None), box=box, crop_ok=True)
        before = o.last_seen
        d = o.update(41 / 15, [{**absent, **changed}])
        assert d["confirmed"] == (not changed)
        if not changed:
            assert o.last_seen == before
            assert not o.update(42 / 15, [absent])["confirmed"]


def test_10_percent_missing_vectors_with_one_continuous_box():
    o = IdentityOwner()
    o.select(1, 0.0)
    missed = set(np.random.default_rng(123).choice(np.arange(1, 300), 30, replace=False))
    ok = []
    for i in range(300):
        person = dict(id=1, box=(80, 0, 50, 100), crop_ok=True, emb=None if i in missed else [0.0, 1.0])
        ok.append(o.update(i / 15, [person])["confirmed"])
        if i in missed and i - 1 in missed:
            assert not ok[-1]
    assert ok.count(False) == 8
    assert sum(a != b for a, b in zip(ok, ok[1:])) == 6


def _box_person(tid, x, emb, conf=0.91):
    return dict(id=tid, box=(x, 0, 60, 120), emb=emb, crop_ok=True, conf=conf)


def test_weak_bystander_can_compete_but_cannot_become_target():
    for weak, other, expected in [
        ([0.0, 1.0], [1.0, 0.0], 9),
        ([1.0, 0.0], [1.0, 0.0], None),
        ([1.0, 0.0], [0.0, 1.0], None),
        (None, [1.0, 0.0], None),
    ]:
        o = IdentityOwner()
        o.select(7, 0.0)
        o.update(0.0, [_box_person(7, 10, [1.0, 0.0])])
        o.update(0.5, [])
        for i in range(18):
            d = o.update(1 + i / 15, [_box_person(9, 10, other), _box_person(8, 160, weak, 0.42)])
            assert d["target"] != 8
        assert (d["target"] if d["confirmed"] else None) == expected


def test_weak_selected_detection_cannot_learn_or_refresh():
    o = IdentityOwner()
    o.select(1, 0.0)
    assert not o.update(0.0, [_box_person(1, 10, [1.0, 0.0], 0.49)])["confirmed"]
    assert not o.gallery
    o.select(1, 1.0)
    o.update(1.0, [_box_person(1, 10, [1.0, 0.0])])
    assert not o.update(1.06, [_box_person(1, 10, [1.0, 0.0], 0.49)])["confirmed"]
    assert o.last_seen == 1.0


def test_missed_vector_with_bystander_requires_clear_observed_separation():
    for tid, x, emb, ok in [
        (8, 170, [0.0, 1.0], True),
        (8, 48, [0.0, 1.0], False),
        (8, 76, [0.0, 1.0], False),
        (8, 170, None, False),
        (8, 170, [1.0, 0.0], False),
        (9, 170, [0.0, 1.0], False),
    ]:
        o = IdentityOwner()
        o.select(1, 0.0)
        o.update(0.0, [_box_person(1, 10, [1.0, 0.0]), _box_person(8, 170, [0.0, 1.0])])
        people = [_box_person(1, 10, None), _box_person(tid, x, emb)]
        assert o.update(0.06, people)["confirmed"] == ok
        assert o.last_seen == 0.0
        assert not o.update(0.12, people)["confirmed"]


def test_confirmations_with_separated_bystander_match_solo_under_same_missing_crops():
    missed = set(np.random.default_rng(123).choice(np.arange(1, 300), 30, replace=False))
    flags = []
    for crowd in (False, True):
        o = IdentityOwner()
        o.select(1, 0.0)
        ok = []
        for i in range(300):
            people = [_box_person(1, 10, None if i in missed else [1.0, 0.0])]
            if crowd:
                people.append(_box_person(8, 200, [0.0, 1.0]))
            ok.append(o.update(i / 15, people)["confirmed"])
        flags.append(ok)
    assert flags[0] == flags[1]
    assert sum(a != b for a, b in zip(flags[1], flags[1][1:])) == 6


def _returning(first=0.5):
    """Selected on ID 7, then out of sight long enough that the ID must be verified again."""
    o = IdentityOwner()
    o.select(7, 0.0)
    o.update(0.0, [_box_person(7, 10, [1.0, 0.0])])
    o.update(first, [])
    return o


def test_random_confidence_dips_never_blacklist_the_selected_person():
    for rate in (0.2, 0.3, 0.5):
        for seed in range(20):
            rng = np.random.default_rng(seed)
            o = IdentityOwner()
            o.select(7, 0.0)
            for i in range(450):
                weak = i > 5 and rng.random() < rate
                o.update(i / 15, [_box_person(7, 10, [1.0, 0.0], 0.42 if weak else 0.9)])
            assert 7 not in o.rejected
            for i in range(450, 460):                       # detection recovers: no new click needed
                d = o.update(i / 15, [_box_person(7, 10, [1.0, 0.0])])
            assert d["confirmed"] and d["target"] == 7


def test_unreadable_frames_pause_verification_without_confirming():
    for emb, conf in [(None, 0.9), ([1.0, 0.0], 0.42), (None, 0.42), ([0.0, 1.0], 0.42)]:
        o = _returning()
        for i in range(60):                                 # 4 s, well past verify_s
            assert not o.update(1 + i / 15, [_box_person(7, 10, emb, conf)])["confirmed"]
        assert 7 not in o.rejected and len(o.gallery) == 1
        for i in range(60, 70):
            d = o.update(1 + i / 15, [_box_person(7, 10, [1.0, 0.0])])
        assert d["confirmed"] and d["target"] == 7


def test_a_readable_stranger_on_the_old_id_is_still_rejected_despite_dips():
    # Steady contradiction: rejected on the original schedule. With dips: later, but still rejected.
    for period, limit in [(0, 1.7), (3, 3.5)]:
        o, rejected_at = _returning(), None
        for i in range(90):
            weak = period and i % period == 0
            d = o.update(1 + i / 15, [_box_person(7, 10, [0.0, 1.0], 0.42 if weak else 0.9)])
            assert not d["confirmed"]
            if 7 in o.rejected and rejected_at is None:
                rejected_at = i / 15
        assert rejected_at is not None and 1.4 < rejected_at < limit


def test_a_weak_stranger_on_the_old_id_does_not_block_the_right_person_on_a_new_one():
    o = _returning()
    for i in range(60):
        d = o.update(1 + i / 15, [_box_person(7, 10, [0.0, 1.0], 0.42), _box_person(9, 200, [1.0, 0.0])])
    assert d["confirmed"] and d["target"] == 9


def test_ambiguous_return_cannot_blacklist_the_better_original_or_promote_the_runner_up():
    for original, other in [(1., 1.), (1., .95), (.96, .90), (.95, .87)]:
        o = _returning()
        target = _box_person(7, 10, [original, np.sqrt(1 - original**2)])
        bystander = _box_person(9, 200, [other, np.sqrt(1 - other**2)])
        for i in range(60):
            d = o.update(1 + i / 15, [target, bystander])
            assert d["target"] == 7 and not d["confirmed"]
            assert 7 not in o.rejected and o.binds == 0
        for i in range(10):
            d = o.update(5 + i / 15, [target])
        assert d["confirmed"] and d["target"] == 7


def test_midrange_similarity_is_insufficient_to_confirm_or_reject():
    o = _returning()
    for i in range(60):
        d = o.update(1 + i / 15, [_box_person(7, 10, [.75, np.sqrt(1 - .75**2)])])
        assert not d["confirmed"]
    assert 7 not in o.rejected
    for i in range(10):
        d = o.update(5 + i / 15, [_box_person(7, 10, [1., 0.])])
    assert d["confirmed"] and d["target"] == 7


def test_paused_ambiguity_preserves_prior_negative_evidence():
    o = _returning()
    stranger = _box_person(7, 10, [0., 1.])
    good = _box_person(7, 10, [1., 0.])
    similar = _box_person(9, 200, [.95, np.sqrt(1 - .95**2)])
    for i in range(15):
        o.update(1 + i / 15, [stranger])
    before = o.verify_elapsed
    assert 0 < before < o.verify_s
    for i in range(15, 45):
        o.update(1 + i / 15, [good, similar])
    assert o.verify_elapsed == before and not o.rejected
    for i in range(45, 60):
        o.update(1 + i / 15, [stranger])
    assert 7 in o.rejected


def test_a_lasting_tie_on_the_original_id_tells_the_operator_to_select_again():
    o = _returning()
    for i in range(60):
        d = o.update(1 + i / 15, [_box_person(7, 10, [1.0, 0.0]), _box_person(9, 200, [0.95, np.sqrt(1 - 0.95**2)])])
    assert d["state"] == "ambiguous" and "select again" in d["reason"]      # the page shows SELECT AGAIN for this state
    o.select(7, 6.0)
    assert o.update(6.0, [_box_person(7, 10, [1.0, 0.0])])["confirmed"]
