"""Map an external route (e.g. Google's polyline) onto our scored network.

Point-to-edge matching with two biases:
  * stickiness — stay on the previously matched edge when it's still close,
    so a route doesn't flicker between a road and a parallel path;
  * sidewalk penalty — Google's geometry follows road centrelines, so a
    nearby separately-mapped sidewalk should not "steal" the match and make
    a busy road look comfortable.

Good enough for aggregate metrics; an HMM map-matcher (e.g. Valhalla's
trace_attributes) is the upgrade path.
"""
from __future__ import annotations

from .geo import resample
from .graph import Graph
from .metrics import Piece

STEP_M = 5.0
TOLERANCE_M = 20.0
SIDEWALK_PENALTY_M = 8.0
STICKY_BONUS_M = 4.0


def match(g: Graph, coords: list[tuple[float, float]], seconds_total: float | None = None) -> list[Piece]:
    samples = resample(coords, STEP_M)
    total = sum(w for _, _, w in samples) or 1.0
    pieces: list[Piece] = []
    prev: int | None = None
    for lat, lon, w in samples:
        cands = g.candidate_edges(lat, lon, TOLERANCE_M)
        secs = (seconds_total * w / total) if seconds_total else w / (18 / 3.6)
        if not cands:
            pieces.append(Piece(w, None, "unmatched", "", secs))
            prev = None
            continue

        def score(eid: int) -> float:
            s = cands[eid]
            if g.edges[eid].infra == "sidewalk":
                s += SIDEWALK_PENALTY_M
            if eid == prev:
                s -= STICKY_BONUS_M
            return s

        best = min(cands, key=score)
        e = g.edges[best]
        pieces.append(Piece(w, e.lts, e.infra, e.name, secs))
        prev = best
    return pieces
