"""Routable bike graph: storage, loading and nearest-node lookup."""
from __future__ import annotations

from dataclasses import dataclass, asdict
import gzip
import json
import math
from collections import defaultdict

from .geo import LocalProjection, point_segment_distance


@dataclass
class Edge:
    id: int
    u: int                 # start node index (way direction)
    v: int                 # end node index
    geom: list[int]        # node indices including u and v
    length_m: float
    lts: int
    infra: str
    highway: str
    name: str
    fwd: bool
    back: bool
    unpaved: bool
    bike_speed_kmh: float
    osm_way: int
    speed_kmh: float = 0   # motor traffic speed; 0 for off-street paths
    lanes: float = 0
    oneway: bool = False


@dataclass
class Snap:
    edge_id: int
    offset_m: float      # distance along the edge from its u node
    dist_m: float        # how far the input point was from the street


class Graph:
    def __init__(self, nodes: list[tuple[float, float]], edges: list[Edge], meta: dict | None = None,
                 controls: list | None = None, crossings: dict[int, int] | None = None,
                 busy_edges: set[int] | None = None):
        self.nodes = nodes
        self.edges = edges
        self.meta = meta or {}
        self.controls = controls or []            # (lat, lon, kind) of crossing controls
        self.crossings = crossings or {}          # node -> stress of crossing here (3 or 4)
        self.busy_edges = busy_edges or set()     # roads that are stressful to cross
        # adjacency: node -> list of (edge_id, to_node, forward?)
        self.adj: dict[int, list[tuple[int, int, bool]]] = defaultdict(list)
        for e in edges:
            if e.fwd:
                self.adj[e.u].append((e.id, e.v, True))
            if e.back:
                self.adj[e.v].append((e.id, e.u, False))
        lats = [n[0] for n in nodes] or [0.0]
        self.proj = LocalProjection(sum(lats) / len(lats))
        self._build_index()

    # ---------------- spatial index ----------------
    CELL = 100.0  # metres

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return int(math.floor(x / self.CELL)), int(math.floor(y / self.CELL))

    def _build_index(self):
        self.xy = [self.proj.xy(lat, lon) for lat, lon in self.nodes]
        self.node_cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        routable_nodes = set(self.adj.keys())
        for e in self.edges:
            if e.fwd or e.back:
                routable_nodes.add(e.v)
        for i in routable_nodes:
            self.node_cells[self._cell(*self.xy[i])].append(i)
        # segment index: cell -> list of (edge_id, segment_index)
        self.seg_cells: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
        for e in self.edges:
            for k, (a, b) in enumerate(zip(e.geom, e.geom[1:])):
                (ax, ay), (bx, by) = self.xy[a], self.xy[b]
                c0 = self._cell(min(ax, bx), min(ay, by))
                c1 = self._cell(max(ax, bx), max(ay, by))
                for cx in range(c0[0], c1[0] + 1):
                    for cy in range(c0[1], c1[1] + 1):
                        self.seg_cells[(cx, cy)].append((e.id, k))

    def nearest_node(self, lat: float, lon: float, max_m: float = 500.0) -> int | None:
        x, y = self.proj.xy(lat, lon)
        cx, cy = self._cell(x, y)
        r = int(math.ceil(max_m / self.CELL))
        best, best_d = None, max_m
        for ring in range(r + 1):
            for i in range(cx - ring, cx + ring + 1):
                for j in range(cy - ring, cy + ring + 1):
                    if max(abs(i - cx), abs(j - cy)) != ring:
                        continue
                    for n in self.node_cells.get((i, j), ()):
                        nx, ny = self.xy[n]
                        d = math.hypot(nx - x, ny - y)
                        if d < best_d:
                            best, best_d = n, d
            # anything in a further ring is at least ring*CELL away
            if best is not None and best_d <= ring * self.CELL:
                break
        return best

    def candidate_edges(self, lat: float, lon: float, max_m: float = 25.0) -> dict[int, float]:
        """All edges within max_m of the point -> distance in metres."""
        x, y = self.proj.xy(lat, lon)
        x0, y0 = self._cell(x - max_m, y - max_m)
        x1, y1 = self._cell(x + max_m, y + max_m)
        found: dict[int, float] = {}
        for i in range(x0, x1 + 1):
            for j in range(y0, y1 + 1):
                for eid, k in self.seg_cells.get((i, j), ()):
                    e = self.edges[eid]
                    (ax, ay), (bx, by) = self.xy[e.geom[k]], self.xy[e.geom[k + 1]]
                    d, _ = point_segment_distance(x, y, ax, ay, bx, by)
                    if d <= max_m and d < found.get(eid, float("inf")):
                        found[eid] = d
        return found

    def snap(self, lat: float, lon: float, max_m: float = 500.0) -> "Snap | None":
        """Project a point onto the closest street, returning position along it."""
        x, y = self.proj.xy(lat, lon)
        best = None
        for radius in sorted({min(r, max_m) for r in (50.0, 150.0, max_m)}):
            if best is not None:
                break
            for eid in self.candidate_edges(lat, lon, radius):
                e = self.edges[eid]
                along = 0.0
                for a, b in zip(e.geom, e.geom[1:]):
                    (ax, ay), (bx, by) = self.xy[a], self.xy[b]
                    d, t = point_segment_distance(x, y, ax, ay, bx, by)
                    seg = math.hypot(bx - ax, by - ay)
                    if best is None or d < best[0]:
                        best = (d, eid, along + t * seg)
                    along += seg
        if best is None:
            return None
        d, eid, along = best
        e = self.edges[eid]
        # convert projected distance to the edge's haversine length scale
        proj_len = sum(math.hypot(self.xy[b][0] - self.xy[a][0], self.xy[b][1] - self.xy[a][1])
                       for a, b in zip(e.geom, e.geom[1:])) or 1.0
        return Snap(eid, min(e.length_m, along * e.length_m / proj_len), d)

    def sub_coords(self, e: Edge, frm: float, to: float) -> list[list[float]]:
        """GeoJSON coords of edge e between offsets frm and to (metres from e.u)."""
        if frm > to:
            return list(reversed(self.sub_coords(e, to, frm)))
        pts = [self.xy[i] for i in e.geom]
        seglens = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
        scale = (sum(seglens) or 1.0) / (e.length_m or 1.0)
        frm, to = frm * scale, to * scale
        out, along = [], 0.0

        def lerp(k, dist):
            (ax, ay), (bx, by) = pts[k], pts[k + 1]
            t = 0.0 if seglens[k] == 0 else (dist - along) / seglens[k]
            lat_a, lon_a = self.nodes[e.geom[k]]
            lat_b, lon_b = self.nodes[e.geom[k + 1]]
            return [lon_a + (lon_b - lon_a) * t, lat_a + (lat_b - lat_a) * t]

        for k, L in enumerate(seglens):
            end = along + L
            if not out and frm <= end + 1e-9:
                out.append(lerp(k, frm))
            if out:
                if to <= end + 1e-9:
                    out.append(lerp(k, to))
                    break
                out.append([self.nodes[e.geom[k + 1]][1], self.nodes[e.geom[k + 1]][0]])
            along = end
        else:  # rounding pushed `frm`/`to` past the end: clamp to the last node
            last = [self.nodes[e.geom[-1]][1], self.nodes[e.geom[-1]][0]]
            if not out:
                out.append(last)
            if out[-1] != last:
                out.append(last)
            if len(out) == 1:
                out.append(last)
        return out

    def nearest_edge(self, lat: float, lon: float, max_m: float = 25.0) -> tuple[int, float] | None:
        c = self.candidate_edges(lat, lon, max_m)
        if not c:
            return None
        eid = min(c, key=c.get)
        return eid, c[eid]

    # ---------------- persistence ----------------
    def save(self, path: str):
        data = {"meta": self.meta, "nodes": self.nodes, "edges": [asdict(e) for e in self.edges],
                "controls": self.controls, "crossings": self.crossings, "busy_edges": sorted(self.busy_edges)}
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))

    @classmethod
    def load(cls, path: str) -> "Graph":
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as f:
            data = json.load(f)
        nodes = [tuple(n) for n in data["nodes"]]
        edges = [Edge(**e) for e in data["edges"]]
        crossings = {int(k): v for k, v in data.get("crossings", {}).items()}
        return cls(nodes, edges, data.get("meta"), [tuple(c) for c in data.get("controls", [])],
                   crossings, set(data.get("busy_edges", [])))

    # ---------------- export ----------------
    def edge_coords(self, e: Edge, forward: bool = True) -> list[list[float]]:
        ids = e.geom if forward else list(reversed(e.geom))
        return [[self.nodes[i][1], self.nodes[i][0]] for i in ids]  # GeoJSON lon,lat

    def to_geojson(self, bbox: tuple[float, float, float, float] | None = None) -> dict:
        """Network as GeoJSON, optionally clipped to (min_lon, min_lat, max_lon, max_lat)."""
        feats = []
        for e in self.edges:
            if bbox:
                lat, lon = self.nodes[e.u]
                lat2, lon2 = self.nodes[e.v]
                if (max(lon, lon2) < bbox[0] or min(lon, lon2) > bbox[2]
                        or max(lat, lat2) < bbox[1] or min(lat, lat2) > bbox[3]):
                    continue
            feats.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": self.edge_coords(e)},
                "properties": {"id": e.id, "lts": e.lts, "infra": e.infra, "name": e.name},
            })
        return {"type": "FeatureCollection", "features": feats}
