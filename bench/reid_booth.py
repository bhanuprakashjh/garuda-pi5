"""Reproduce the four-crop booth regressions and replay optional recorded vectors."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hosts/pi5"))
from mono_identity import IdentityOwner, crop_order


def sensed(owner, tracks):
    chosen = {t.track_id for t in crop_order(tracks, owner.tid, owner)[:4]}
    return [
        dict(
            id=t.track_id,
            conf=t.conf,
            box=t.box,
            emb=t.emb if t.track_id in chosen else None,
            crop_ok=t.track_id in chosen,
            deferred=t.track_id not in chosen,
        )
        for t in tracks
    ]


def person(tid, vector, confidence=0.9, x=100):
    return SimpleNamespace(track_id=tid, box=(x, 30, 80, 160), emb=vector, conf=confidence)


def flicker(crowd, seed):
    o = IdentityOwner(recovery="auto")
    o.select(1, 0.0)
    missed = set(np.random.default_rng(seed).choice(np.arange(1, 300), 30, replace=False))
    ok = []
    for i in range(300):
        people = [person(1, None if i in missed else [1.0, 0.0])]
        if crowd:
            people.append(person(2, [0.0, 1.0], x=360))
        ok.append(o.update(i / 15, sensed(o, people))["confirmed"])
    return sum(a != b for a, b in zip(ok, ok[1:]))


def recovery(conf, similar=False):
    o = IdentityOwner(recovery="auto")
    o.select(1, 0.0)
    o.update(0.0, sensed(o, [person(1, [1.0, 0.0])]))
    o.update(0.5, [])
    for i in range(150):
        tracks = [person(2, [1.0, 0.0]), person(3, [1.0, 0.0] if similar else [0.0, 1.0], conf, 360)]
        d = o.update(1 + i / 15, sensed(o, tracks))
        if d["confirmed"]:
            return [d["target"], round(i / 15, 3)]
    return None


def replay(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    o = IdentityOwner(recovery="auto")
    o.select(rows[0]["lock"], 0.0)
    counts = []
    flags = []
    for r in rows:
        visible = [
            dict(id=t["id"], box=t["box"], conf=t["conf"], emb=r["emb"].get(str(t["id"])), crop_ok=False)
            for t in r["tracks"]
            if t["label"] == "person" and not t["coasting"]
        ]
        counts.append(len(visible))
        flags.append(o.update(r["t"] - rows[0]["t"], visible)["confirmed"])
    return dict(
        frames=len(rows),
        seconds=round(rows[-1]["t"] - rows[0]["t"], 2),
        peak_people=max(counts),
        confirmed=sum(flags),
        binds=o.binds,
        transitions=sum(a != b for a, b in zip(flags, flags[1:])),
    )


if __name__ == "__main__":
    print("Weak bystander", recovery(0.42), "Similar bystander", recovery(0.42, True))
    for crowd in (False, True):
        runs = [flicker(crowd, seed) for seed in range(20)]
        print(
            "Bystander",
            crowd,
            "seed 123",
            flicker(crowd, 123),
            "mean",
            np.mean(runs),
            "range",
            min(runs),
            max(runs),
        )
    for name in sys.argv[1:]:
        print("Recorded", replay(Path(name)))
