"""One finite search episode in the virtual camera. Angles are unwrapped radians."""

import math

from evidence import vector

RATE = 0.25
EDGE = math.radians(27)
ARC = math.radians(90)
SWEEP_LIMIT = math.radians(140)
DEADLINE = 12.0


class Search:
    """Keep the selected appearance frozen. A suggestion never starts translation."""

    def __init__(self, t, yaw, last_offset, reference, *, enabled=True, arc=ARC):
        self.start, self.last, self.origin, self.previous = t, None, yaw, yaw
        self.reference = vector(reference)
        self.direction = math.copysign(1.0, last_offset) if abs(last_offset) >= EDGE else 0
        if not 0 < arc <= ARC:
            raise ValueError("invalid virtual sweep")
        self.enabled, self.arc = enabled, arc
        self.state = "grace"
        self.travel = 0.0
        self.reversed = False
        self.proposal = self.candidate = self.approved = None
        self.since = self.missing_since = None
        self.reason = ""
        self.scanned = False

    def stop(self, reason):
        self.state, self.reason = "hold", reason
        self.candidate = self.proposal = self.approved = None
        return 0.0

    def step(self, t, yaw, seen, *, accept=None, healthy=True):
        """Return an angular rate for the simulated view. Never return a translation."""
        if self.state in ("hold", "recovered"):
            return 0.0
        if (
            not healthy
            or not math.isfinite(t)
            or not math.isfinite(yaw)
            or self.reference is None
            or t < self.start
            or (self.last is not None and not 0 < t - self.last <= 0.20)
        ):
            return self.stop("invalid or stale evidence")
        self.last = t
        self.travel += abs(yaw - self.previous)
        self.previous = yaw
        elapsed = t - self.start
        # Reserve 0.5 seconds for sampling and the simulated heading lag.
        if elapsed >= DEADLINE or self.travel >= SWEEP_LIMIT - RATE * 0.5:
            return self.stop("search limit")
        scored = []
        ids = set()
        for p in seen:
            v = vector(p.get("emb"))
            if (
                v is None
                or v.shape != self.reference.shape
                or p["id"] in ids
                or not math.isfinite(p["offset"])
                or abs(p["offset"]) > math.atan(0.8)
                or p.get("coasting", False)
            ):
                return self.stop("incomplete evidence")
            ids.add(p["id"])
            scored.append((float(v @ self.reference), p))
        scored.sort(key=lambda pair: -pair[0])
        if scored and scored[0][0] >= 0.80:
            if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.10:
                return self.stop("ambiguous")
            p = scored[0][1]
            if self.missing_since is not None:
                if self.candidate != p["id"] or t - self.missing_since > 0.20:
                    return self.stop("candidate changed or lost")
                self.since, self.missing_since = t, None
            if self.candidate != p["id"]:
                if self.proposal is not None or self.approved is not None:
                    return self.stop("candidate changed")
                self.candidate, self.since = p["id"], t
            if t - self.since < 0.30:
                self.state = "verify"
                return 0.0
            if self.approved is None:
                if self.proposal is None:
                    self.proposal = self.candidate
                    self.state = "ask"
                    return 0.0
                if accept != self.proposal:
                    return 0.0
                self.approved = self.proposal
            self.state = "center"
            if abs(p["offset"]) <= math.radians(7):
                self.state = "recovered"
                return 0.0
            return max(-RATE, min(RATE, p["offset"]))
        if self.approved is not None:
            return self.stop("candidate lost")
        if self.proposal is not None or self.missing_since is not None:
            # Revoke the proposal on the first gap. A brief dropout can only
            # restart verification, never preserve approval or authorize motion.
            self.proposal = None
            if self.missing_since is None:
                self.missing_since = t
            if seen or t - self.missing_since > 0.20:
                return self.stop("candidate lost")
            self.state = "pause"
            return 0.0
        self.candidate = None
        if elapsed < 0.20:
            return 0.0
        if not self.enabled or not self.direction:
            self.state = "wait"
            return 0.0
        self.scanned = True
        relative = self.direction * (yaw - self.origin)
        if relative >= self.arc:
            self.reversed = True
        if self.reversed and relative <= 0:
            return self.stop("sweep complete")
        self.state = "return" if self.reversed else "sweep"
        return self.direction * RATE * (-1 if self.reversed else 1)
