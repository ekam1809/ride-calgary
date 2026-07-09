"""A* routing over the bike graph, starting and ending mid-street.

Origin and destination are projected onto their nearest street (a Snap).
Two virtual nodes, START and GOAL, are wired onto the ends of those streets
with partial-length costs, so routes begin exactly where the user clicked.
"""
from __future__ import annotations

from dataclasses import dataclass
import heapq

from .geo import haversine
from .graph import Graph, Snap
from .profiles import Profile, edge_cost

MAX_BIKE_SPEED_MS = 18 / 3.6  # fastest bike_speed_kmh in lts.py; keeps heuristic admissible
START, GOAL = -1, -2


@dataclass
class RouteLeg:
    edge_id: int
    forward: bool        # travelling in the edge's way direction
    frm: float           # offset (m from edge.u) where this leg starts
    to: float            # offset where it ends

    @property
    def length_m(self) -> float:
        return abs(self.to - self.frm)


class NoRoute(Exception):
    pass


def _part_cost(g: Graph, eid: int, frm: float, to: float, p: Profile) -> float:
    e = g.edges[eid]
    if e.length_m <= 0:
        return 0.0
    return edge_cost(e, p) * abs(to - frm) / e.length_m


def route(g: Graph, a: Snap, b: Snap, profile: Profile) -> list[RouteLeg]:
    ea, eb = g.edges[a.edge_id], g.edges[b.edge_id]
    extra: dict[int, list[tuple[int, float, RouteLeg]]] = {START: []}

    # START -> ends of the origin street
    if ea.fwd:
        extra[START].append((ea.v, _part_cost(g, ea.id, a.offset_m, ea.length_m, profile),
                             RouteLeg(ea.id, True, a.offset_m, ea.length_m)))
    if ea.back:
        extra[START].append((ea.u, _part_cost(g, ea.id, a.offset_m, 0.0, profile),
                             RouteLeg(ea.id, False, a.offset_m, 0.0)))
    # ends of the destination street -> GOAL
    if eb.fwd:
        extra.setdefault(eb.u, []).append((GOAL, _part_cost(g, eb.id, 0.0, b.offset_m, profile),
                                           RouteLeg(eb.id, True, 0.0, b.offset_m)))
    if eb.back:
        extra.setdefault(eb.v, []).append((GOAL, _part_cost(g, eb.id, eb.length_m, b.offset_m, profile),
                                           RouteLeg(eb.id, False, eb.length_m, b.offset_m)))
    # same street, direct
    if ea.id == eb.id:
        ok = (b.offset_m >= a.offset_m and ea.fwd) or (b.offset_m <= a.offset_m and ea.back)
        if ok:
            extra[START].append((GOAL, _part_cost(g, ea.id, a.offset_m, b.offset_m, profile),
                                 RouteLeg(ea.id, b.offset_m >= a.offset_m, a.offset_m, b.offset_m)))

    glat, glon = _point_on(g, eb, b.offset_m)

    def h(n: int) -> float:
        if n == GOAL:
            return 0.0
        lat, lon = _point_on(g, ea, a.offset_m) if n == START else g.nodes[n]
        return haversine(lat, lon, glat, glon) / MAX_BIKE_SPEED_MS

    def neighbours(n: int):
        if n >= 0:
            crossing = profile.crossing_cost.get(g.crossings.get(n), 0.0)

            def toll(eid: int) -> float:
                # Leaving a busy junction by a side street means crossing the busy road.
                return crossing if eid not in g.busy_edges else 0.0

            for eid, to, fwd in g.adj.get(n, ()):
                e = g.edges[eid]
                leg = RouteLeg(eid, fwd, 0.0 if fwd else e.length_m, e.length_m if fwd else 0.0)
                yield to, edge_cost(e, profile) + toll(eid), leg
            for to, c, leg in extra.get(n, ()):
                yield to, c + toll(leg.edge_id), leg
        else:
            yield from extra.get(n, ())

    dist = {START: 0.0}
    prev: dict[int, tuple[int, RouteLeg]] = {}
    heap = [(h(START), 0.0, START)]
    closed = set()
    while heap:
        _, d, n = heapq.heappop(heap)
        if n in closed:
            continue
        if n == GOAL:
            break
        closed.add(n)
        for to, c, leg in neighbours(n):
            if c == float("inf"):
                continue
            nd = d + c
            if nd < dist.get(to, float("inf")):
                dist[to] = nd
                prev[to] = (n, leg)
                heapq.heappush(heap, (nd + h(to), nd, to))
    if GOAL not in prev:
        raise NoRoute("no bikeable route between these points")
    legs: list[RouteLeg] = []
    n = GOAL
    while n != START:
        p, leg = prev[n]
        if leg.length_m > 0:
            legs.append(leg)
        n = p
    legs.reverse()
    return legs


def _point_on(g: Graph, e, offset: float) -> tuple[float, float]:
    lon, lat = g.sub_coords(e, offset, offset)[0]
    return lat, lon
