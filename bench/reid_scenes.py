#!/usr/bin/env python3
"""Randomised synthetic return scenes for the Pi identity owner. No model, camera or real people.

Usage: python3 -B bench/reid_scenes.py [--scenes 300] [--code DIR] [--recovery operator|auto]
DIR holds the mono_identity.py to test (default hosts/pi5), so revisions can be compared.

Each scene: the selected person (track 7) is visible for 2 s, everyone is out of sight for
0.3-2 s ("brief" scenes: up to 0.4 s), then people return for 10 s with random confidence dips,
missing crops and view noise. Nobody plays the operator, so these count scenes in which the
software did something BY ITSELF:
  right, wrong      at least one confirmed frame on the selected person / on someone else
  offers R, offers W  the selected person / someone else was proposed to the operator
  rejected          the selected person's own track ended up blacklisted
Vectors are synthetic: the counts compare revisions and modes, not accuracy on real people.
"""
import argparse
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import numpy as np

FPS_CHOICES, SIZE = (15, 30), 512
# name: (ID of the selected person or None, ID of the other or None, similarity range of the other)
SCENES = {
    "selected, same ID": (7, None, None),
    "selected, new ID": (9, None, None),
    "stranger, same ID": (None, 7, (0.0, 0.5)),
    "stranger, new ID": (None, 9, (0.0, 0.5)),
    "similar person, same ID": (None, 7, (0.75, 0.75)),
    "similar person, new ID": (None, 9, (0.75, 0.75)),
    "stranger same ID + selected new ID": (9, 7, (0.0, 0.5)),
    "selected same ID + stranger": (7, 9, (0.0, 0.5)),
    "selected same ID + lookalike": (7, 9, (0.85, 0.99)),
    "selected new ID + lookalike": (9, 10, (0.85, 0.99)),
    "lookalike alone, new ID": (None, 9, (0.85, 0.99)),
    "lookalike alone, same ID": (None, 7, (0.85, 0.99)),
    "brief: selected, same ID": (7, None, None),
    "brief: stranger, same ID": (None, 7, (0.0, 0.5)),
    "brief: lookalike, same ID": (None, 7, (0.85, 0.99)),
}


def unit_orthogonal(axis, rng):
    v = rng.normal(size=SIZE)
    v -= (v @ axis) * axis
    return v / np.linalg.norm(v)


def step(owner, crop_order, now, seen):
    """One camera-loop frame: at most four crops, chosen as garuda_mono.py chooses them."""
    tracks = [SimpleNamespace(track_id=i, conf=c, emb=e, box=b) for i, c, e, b in seen]
    ranked = crop_order(tracks, owner.tid, owner)
    cropped = {t.track_id for t in ranked[:4]}
    return owner.update(now, [
        dict(id=t.track_id, emb=t.emb if t.track_id in cropped else None, pos=None, box=t.box, conf=t.conf,
             deferred=t.track_id not in cropped, crop_ok=t.track_id in cropped) for t in tracks])


def scene(new_owner, crop_order, spec, seed, brief=False):
    selected, other, similarity = spec
    rng = np.random.default_rng(seed)
    me = unit_orthogonal(np.eye(SIZE)[0], rng)
    dip, missing = rng.choice([0, 0.1, 0.2, 0.3]), rng.choice([0, 0.1, 0.2])
    fps, noise = rng.choice(FPS_CHOICES), rng.choice([0.1, 0.2, 0.35])
    if similarity:
        s = rng.uniform(*similarity)
        them = s * me + np.sqrt(1 - s * s) * unit_orthogonal(me, rng)

    def observe(tid, base, x):
        v = base + noise * unit_orthogonal(base, rng)
        conf = 0.42 if rng.random() < dip else 0.9
        return tid, conf, None if rng.random() < missing else v / np.linalg.norm(v), (x + rng.normal() * 2, 100, 80, 300)

    owner = new_owner()
    owner.select(7, 0.0)
    n = 0
    for _ in range(int(2 * fps)):
        step(owner, crop_order, n / fps, [observe(7, me, 100)])
        n += 1
    for _ in range(int((rng.uniform(0.05, 0.4) if brief else rng.uniform(0.3, 2)) * fps)):
        step(owner, crop_order, n / fps, [])
        n += 1
    right = wrong = offer_right = offer_wrong = False
    for _ in range(int(10 * fps)):
        seen = []
        if selected is not None:
            seen.append(observe(selected, me, 100))
        if other is not None:
            seen.append(observe(other, them, 400))
        d = step(owner, crop_order, n / fps, seen)
        n += 1
        if d["confirmed"]:
            right |= d["target"] == selected
            wrong |= d["target"] != selected
        if d.get("proposal") is not None:
            offer_right |= d["proposal"] == selected
            offer_wrong |= d["proposal"] != selected
    return right, wrong, offer_right, offer_wrong, selected in owner.rejected


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--scenes", type=int, default=300)
    p.add_argument("--code", type=Path, default=Path(__file__).resolve().parents[1] / "hosts/pi5")
    p.add_argument("--recovery", choices=("operator", "auto"), help="default: whatever the code under test defaults to")
    a = p.parse_args()
    sys.path.insert(0, str(a.code.resolve()))
    from mono_identity import IdentityOwner, crop_order

    new_owner = partial(IdentityOwner, recovery=a.recovery) if a.recovery else IdentityOwner
    columns = ("right", "wrong", "offers R", "offers W", "rejected")
    print(f"{'people returning':36s}" + "".join(f"{c:>10s}" for c in columns) + f"   of {a.scenes}")
    for name, spec in SCENES.items():
        counts = np.sum([scene(new_owner, crop_order, spec, k, name.startswith("brief")) for k in range(a.scenes)], axis=0)
        print(f"{name:36s}" + "".join(f"{c:10d}" for c in counts))


if __name__ == "__main__":
    main()
