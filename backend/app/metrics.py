"""Score any route (ours or Google's) on the same comfort/safety metrics."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Piece:
    length_m: float
    lts: int | None      # None = could not be matched to the network
    infra: str
    name: str
    seconds: float


def summarize(pieces: list[Piece]) -> dict:
    total = sum(p.length_m for p in pieces)
    by_lts = {str(k): 0.0 for k in (1, 2, 3, 4)}
    by_infra: dict[str, float] = {}
    unmatched = 0.0
    for p in pieces:
        if p.lts is None:
            unmatched += p.length_m
            continue
        by_lts[str(p.lts)] += p.length_m
        by_infra[p.infra] = by_infra.get(p.infra, 0.0) + p.length_m

    # High-stress stretches: consecutive pieces at LTS >= 3.
    # A "gap" is a high-stress stretch with low-stress riding on both sides:
    # the network forced the rider out of a comfortable route.
    stretches: list[float] = []
    gaps = 0
    cur = 0.0
    seen_low = False
    for p in pieces:
        if p.lts is not None and p.lts >= 3:
            cur += p.length_m
        else:
            if cur > 0:
                stretches.append(cur)
                if seen_low and p.lts is not None:
                    gaps += 1
            cur = 0.0
            if p.lts is not None:
                seen_low = True
    if cur > 0:
        stretches.append(cur)

    matched = total - unmatched
    low = by_lts["1"] + by_lts["2"]
    return {
        "distance_m": round(total),
        "duration_s": round(sum(p.seconds for p in pieces)),
        "low_stress_pct": round(100 * low / matched, 1) if matched > 1.0 else None,
        "high_stress_m": round(by_lts["3"] + by_lts["4"]),
        "lts4_m": round(by_lts["4"]),
        "longest_high_stress_m": round(max(stretches, default=0.0)),
        "network_gaps": gaps,
        "by_lts_m": {k: round(v) for k, v in by_lts.items()},
        "by_infra_m": {k: round(v) for k, v in sorted(by_infra.items())},
        "unmatched_m": round(unmatched),
        "unmatched_pct": round(100 * unmatched / total, 1) if total else 0.0,
    }


def merge_pieces(pieces: list[Piece]) -> list[Piece]:
    """Merge consecutive pieces with the same lts/infra/name (for display)."""
    out: list[Piece] = []
    for p in pieces:
        if out and (out[-1].lts, out[-1].infra, out[-1].name) == (p.lts, p.infra, p.name):
            q = out[-1]
            out[-1] = Piece(q.length_m + p.length_m, q.lts, q.infra, q.name, q.seconds + p.seconds)
        else:
            out.append(p)
    return out
