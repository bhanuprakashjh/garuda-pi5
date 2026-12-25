"""Offline checks on booth yaw CSV and mono_record frame JSONL. No model or camera."""
import argparse
import csv
import json
import math
from collections import Counter

import numpy as np


def yaw_summary(rows, cap=.25):
    if not 0 < cap <= .5:
        raise ValueError("bad cap")
    totals = Counter()
    measured = []
    prev = None
    for r in rows:
        totals["rows"] += 1
        if r["sent"] != "1" or r["state"] != "TRACK":
            prev = None
            continue
        now, yaw = float(r["t"]), float(r["yaw_rel_deg"])
        if prev and 0 < now-prev[0] <= .2:
            measured.append(abs((yaw-prev[1]+180)%360-180)/(now-prev[0]))
        prev = now,yaw
        if not r["pi_yaw_rate"]:
            totals["missing_camera"] += 1
            continue
        demand, sent = float(r["pi_yaw_rate"]),float(r["sent_yaw_rate"])
        totals["tracking_requests"] += 1
        if abs(demand) > cap+.0005:
            totals["above_cap"] += 1
            if math.isclose(sent, math.copysign(cap,demand), abs_tol=.00051):
                totals["at_cap_with_excess_demand"] += 1
    return dict(totals, observed_abs_yaw_p95_deg_s=round(float(np.percentile(measured,95)),2)
                if measured else None)


def overlap(a,b):
    x,y,w,h = a
    i,j,u,v = b
    if not np.isfinite([*a,*b]).all() or min(w,h,u,v)<=0:
        raise ValueError("bad box")
    both = max(0,min(x+w,i+u)-max(x,i))*max(0,min(y+h,j+v)-max(y,j))
    return both/min(w*h,u*v)


def vector(value):
    if value is None:
        return None
    v = np.asarray(value,dtype=float)
    length = np.linalg.norm(v)
    if v.ndim != 1 or not math.isfinite(length) or length <= 0:
        return None
    return v/length


class Selection:
    """Conservative benchmark. A frozen click reference cannot learn a replacement."""
    def __init__(self):
        self.anchor = None

    def check(self, frame, click=None):
        try:
            return self._check(frame,click)
        except (ValueError,KeyError,TypeError,OverflowError) as e:
            self.anchor = None
            return str(e)

    def _check(self, f, click):
        if click is not None:
            self.anchor = None
        elif self.anchor is None:
            raise ValueError("selection required")
        tid = click if click is not None else self.tid
        if type(tid) is not int or tid < 0 or tid != f["lock"] or f["pinned"] is not True:
            raise ValueError("selection changed")
        if not math.isfinite(f["t"]) or (self.anchor is not None and
                (not 0 < f["t"]-self.t <= .2 or f["seq"] <= self.seq)):
            raise ValueError("track gap")
        people = [p for p in f["tracks"] if p["label"]=="person"]
        target, = [p for p in people if p["id"]==tid]
        if target["coasting"] is not False or not .5 <= target["conf"] <= 1:
            raise ValueError("unobserved")
        v = vector(f["emb"].get(str(tid)))
        if v is None:
            raise ValueError("missing appearance")
        anchor = v if self.anchor is None else self.anchor
        score = float(v @ anchor)
        if score < .8:
            raise ValueError("appearance changed")
        overlap(target["box"],target["box"])
        for p in people:
            if p is target:
                continue
            if overlap(target["box"],p["box"]) > .2:
                raise ValueError("crossing")
            other = vector(f["emb"].get(str(p["id"])))
            if other is None or score - float(other @ anchor) < .10:
                raise ValueError("ambiguous")
        self.anchor, self.tid, self.t, self.seq = anchor,tid,f["t"],f["seq"]
        return "confirmed"


def identity_summary(frames, clicks):
    totals, reasons = Counter(), Counter()
    guard = Selection()
    for f in frames:
        totals["frames"] += 1
        if f["lock"] is not None:
            totals["locked"] += 1
            if vector(f["emb"].get(str(f["lock"]))) is not None:
                totals["lock_embedding"] += 1
        reasons[guard.check(f, clicks.get(f["seq"]))] += 1
    return dict(totals, decisions=dict(reasons))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--click", action="append", default=[], help="SEQ:ID of explicit operator selection")
    parser.add_argument("--cap", type=float, default=.25)
    a = parser.parse_args()
    with open(a.file) as stream:
        if a.file.endswith(".csv"):
            result = yaw_summary(csv.DictReader(stream),a.cap)
        else:
            clicks = dict(tuple(map(int,s.split(":"))) for s in a.click)
            result = identity_summary((json.loads(row) for row in stream),clicks)
    print(json.dumps(result,indent=2))
