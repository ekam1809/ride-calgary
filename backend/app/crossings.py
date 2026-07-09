"""Where a route crosses a busy road, and how stressful each crossing is.

The same geometric detector runs on our routes and on Google's, so neither is
favoured. A crossing is a short stretch near a busy road with the route ending
up on the other side. Bridges and underpasses drop out without needing tags,
because the road has no connecting node where the route passes over or under.
"""
from __future__ import annotations

from collections import defaultdict
import math

from .geo import point_segment_distance, resample
from .graph import Edge, Graph
from .lts import crossing_lts

SAMPLE_M = 5.0
NEAR_ROAD_M = 12.0        # within this of the centreline counts as "at the road"
MAX_CROSSING_M = 80.0     # longer than this is riding along the road, not across it
CONNECTOR_M = 25.0        # a junction must be this close for the crossing to be at grade
ARM_M = 15.0              # the route must follow a street or path leading into that junction
CONTROL_M = 30.0          # signals and crossings are mapped a little off the centreline
SAME_CROSSING_M = 60.0    # two carriageways of one road are one crossing
DUAL_SEARCH_M = 40.0
CELL = 50.0

_CONTROL_RANK = {"signal": 4, "beacon": 3, "marked": 2, "none": 1, "unknown": 0}
_NOT_ARTERIAL = {"service", "living_street"}


def _bearing_gap(ax, ay, bx, by, cx, cy, dx, dy) -> float:
    a = math.atan2(by - ay, bx - ax)
    b = math.atan2(dy - cy, dx - cx)
    gap = abs(a - b) % math.pi
    return math.degrees(min(gap, math.pi - gap))


def _is_dual(g: Graph, e: Edge) -> bool:
    """A one-way road with a parallel twin nearby is one side of a divided road."""
    if not e.oneway or not e.name:
        return False
    mid = len(e.geom) // 2
    a, b = e.geom[max(mid - 1, 0)], e.geom[min(mid, len(e.geom) - 1)]
    if a == b:
        return False
    lat, lon = g.nodes[b]
    for eid in g.candidate_edges(lat, lon, DUAL_SEARCH_M):
        o = g.edges[eid]
        if o.id == e.id or o.name != e.name or not o.oneway or {o.u, o.v} & {e.u, e.v}:
            continue
        c, d = o.geom[0], o.geom[-1]
        if _bearing_gap(*g.xy[a], *g.xy[b], *g.xy[c], *g.xy[d]) < 30:
            return True
    return False


def _width(g: Graph, e: Edge) -> tuple[float, bool]:
    """Total lanes to cross and whether there is a refuge between directions."""
    return (e.lanes * 2, True) if _is_dual(g, e) else (e.lanes, False)


def _busy(g: Graph, e: Edge) -> bool:
    if e.speed_kmh <= 0 or e.highway in _NOT_ARTERIAL:
        return False
    lanes, refuge = _width(g, e)
    return crossing_lts(e.speed_kmh, lanes, "none", refuge) >= 3


def _control_cells(g: Graph) -> dict:
    cells = getattr(g, "_ctrl_cells", None)
    if cells is None:
        cells = defaultdict(list)
        for lat, lon, kind in g.controls:
            x, y = g.proj.xy(lat, lon)
            cells[(int(x // CELL), int(y // CELL))].append((x, y, kind))
        g._ctrl_cells = cells
    return cells


def control_near(g: Graph, x: float, y: float) -> str:
    """The strongest crossing control mapped close to a point."""
    cells = _control_cells(g)
    cx, cy = int(x // CELL), int(y // CELL)
    best = "unknown"
    for i in range(cx - 1, cx + 2):
        for j in range(cy - 1, cy + 2):
            for px, py, kind in cells.get((i, j), ()):
                if math.hypot(px - x, py - y) <= CONTROL_M and _CONTROL_RANK[kind] > _CONTROL_RANK[best]:
                    best = kind
    return best


def _incident(g: Graph) -> dict:
    inc = getattr(g, "_incident", None)
    if inc is None:
        inc = defaultdict(list)
        for e in g.edges:
            inc[e.u].append(e.id)
            inc[e.v].append(e.id)
        g._incident = inc
    return inc


def annotate(g: Graph) -> None:
    """Record busy roads and the crossing stress at each junction, for routing."""
    g.busy_edges = {e.id for e in g.edges if _busy(g, e)}
    g.crossings = {}
    for n, eids in _incident(g).items():
        busy = [g.edges[i] for i in eids if i in g.busy_edges]
        if not busy or len(busy) == len(eids):
            continue
        x, y = g.xy[n]
        control = control_near(g, x, y)
        lts = max(crossing_lts(e.speed_kmh, _width(g, e)[0], control, _width(g, e)[1]) for e in busy)
        if lts >= 3:
            g.crossings[n] = lts


def _on_edge(g: Graph, e: Edge, x: float, y: float) -> bool:
    return any(
        point_segment_distance(x, y, *g.xy[a], *g.xy[b])[0] <= ARM_M
        for a, b in zip(e.geom, e.geom[1:])
    )


def _at_grade(g: Graph, e: Edge, x: float, y: float, before, after) -> bool:
    """True if the route joins the road at a junction, rather than passing over or under it."""
    inc = _incident(g)
    for n in (e.u, e.v):
        if math.hypot(g.xy[n][0] - x, g.xy[n][1] - y) > CONNECTOR_M:
            continue
        arms = [g.edges[i] for i in inc[n] if i != e.id and (g.edges[i].name != e.name or not e.name)]
        if any(_on_edge(g, arm, *before) or _on_edge(g, arm, *after) for arm in arms):
            return True
    return False


def _side(ax, ay, bx, by, px, py) -> float:
    return (bx - ax) * (py - ay) - (by - ay) * (px - ax)


def _nearest_segment(g: Graph, e: Edge, x: float, y: float):
    return min(
        ((g.xy[a], g.xy[b]) for a, b in zip(e.geom, e.geom[1:])),
        key=lambda s: point_segment_distance(x, y, *s[0], *s[1])[0],
    )


def find_crossings(g: Graph, coords: list[tuple[float, float]]) -> list[dict]:
    """Busy roads crossed at grade along a lat/lon polyline."""
    samples = resample(coords, SAMPLE_M)
    pts = [g.proj.xy(lat, lon) for lat, lon, _ in samples]
    found: list[dict] = []
    open_runs: dict[str, dict] = {}

    def close(key: str, run: dict) -> None:
        first, last = run["first"], run["last"]
        if first == 0 or last == len(pts) - 1 or (last - first) * SAMPLE_M > MAX_CROSSING_M:
            return
        e, x, y = g.edges[run["edge"]], *pts[run["at"]]
        a, b = _nearest_segment(g, e, x, y)
        before, after = pts[max(first - 2, 0)], pts[min(last + 2, len(pts) - 1)]
        if _side(*a, *b, *before) * _side(*a, *b, *after) >= 0 or not _at_grade(g, e, x, y, before, after):
            return
        control = control_near(g, x, y)
        lanes, refuge = _width(g, e)
        found.append({
            "road": e.name or "Unnamed road",
            "lat": round(samples[run["at"]][0], 5),
            "lon": round(samples[run["at"]][1], 5),
            "lts": crossing_lts(e.speed_kmh, lanes, control, refuge),
            "control": control,
            "index": run["at"],
        })

    for i, (lat, lon, _) in enumerate(samples):
        near = {}
        for eid, d in g.candidate_edges(lat, lon, NEAR_ROAD_M).items():
            if eid in g.busy_edges:
                key = g.edges[eid].name or f"#{eid}"
                if key not in near or d < near[key][1]:
                    near[key] = (eid, d)
        for key, (eid, d) in near.items():
            run = open_runs.setdefault(key, {"first": i, "last": i, "edge": eid, "at": i, "d": d})
            run["last"] = i
            if d < run["d"]:
                run.update(edge=eid, at=i, d=d)
        for key in [k for k, r in open_runs.items() if i - r["last"] > 2]:
            close(key, open_runs.pop(key))
    for key, run in open_runs.items():
        close(key, run)

    found.sort(key=lambda c: c["index"])
    merged: list[dict] = []
    for c in found:
        if merged and merged[-1]["road"] == c["road"] and (c["index"] - merged[-1]["index"]) * SAMPLE_M <= SAME_CROSSING_M:
            if c["lts"] > merged[-1]["lts"]:
                merged[-1] = c
            continue
        merged.append(c)
    return [{k: v for k, v in c.items() if k != "index"} for c in merged]


def summarize_crossings(items: list[dict]) -> dict:
    """Counts for display. A signalled crossing scores LTS 1, so it is never 'busy'."""
    busy = [c for c in items if c["lts"] >= 3]
    return {
        "busy_unsignalled": len(busy),
        "lts3": sum(c["lts"] == 3 for c in busy),
        "lts4": sum(c["lts"] == 4 for c in busy),
        "signalled": sum(c["control"] == "signal" for c in items),
        "worst_lts": max((c["lts"] for c in items), default=1),
        "items": busy,
    }
