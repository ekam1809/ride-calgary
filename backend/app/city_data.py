"""City of Calgary open data: an independent yardstick for routes.

Our stress scale is what the router minimises, so it can't fairly judge the
result. This module rates any route from City data alone.

Never import this from lts.py, profiles.py or router.py. A test enforces it.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
import json
import math
import os

from .geo import LocalProjection, point_segment_distance, resample

DEFAULT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "open_data")
MATCH_M = 15.0
MATCH_DEG = 30.0
SAMPLE_M = 10.0
BUSY_SPEED_KMH = 60
BUSY_VOLUME = 10_000      # vehicles per day
CELL = 50.0
REF_LAT = 51.04

COMFORTABLE = ("pathway", "bikeway_1", "bikeway_2", "neighbourhood")
OSM_PATH_M = 10.0         # how close a route must be to a mapped path to be riding on it
BUSY = ("bikeway_4", "busy_road")
CATEGORIES = ("pathway", "bikeway_1", "bikeway_2", "bikeway_3", "bikeway_4",
              "neighbourhood", "road_50", "busy_road", "osm_path", "not_rated")


class LineIndex:
    """Grid index of attributed lines, matched by distance and bearing."""

    def __init__(self, proj: LocalProjection):
        self.proj = proj
        self.cells: dict[tuple[int, int], list] = defaultdict(list)

    def add(self, line: list, attrs: dict) -> None:
        """`line` is GeoJSON [lon, lat] pairs."""
        pts = [self.proj.xy(p[1], p[0]) for p in line]
        for a, b in zip(pts, pts[1:]):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for i in range(int(x0 // CELL), int(x1 // CELL) + 1):
                for j in range(int(y0 // CELL), int(y1 // CELL) + 1):
                    self.cells[(i, j)].append((a, b, attrs))

    def nearest(self, x: float, y: float, heading: float | None) -> tuple[float, dict] | None:
        best = None
        r = int(MATCH_M // CELL) + 1
        cx, cy = int(x // CELL), int(y // CELL)
        for i in range(cx - r, cx + r + 1):
            for j in range(cy - r, cy + r + 1):
                for a, b, attrs in self.cells.get((i, j), ()):
                    d, _ = point_segment_distance(x, y, *a, *b)
                    if d > MATCH_M or (best is not None and d >= best[0]):
                        continue
                    if heading is not None and _angle_gap(heading, math.atan2(b[1] - a[1], b[0] - a[0])) > MATCH_DEG:
                        continue
                    best = (d, attrs)
        return best


def _angle_gap(a: float, b: float) -> float:
    gap = abs(a - b) % math.pi
    return math.degrees(min(gap, math.pi - gap))


def _lines(geometry: dict | None):
    if not geometry:
        return
    if geometry["type"] == "LineString":
        yield geometry["coordinates"]
    elif geometry["type"] == "MultiLineString":
        yield from geometry["coordinates"]


def _features(folder: str, name: str):
    path = os.path.join(folder, f"{name}.geojson")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)["features"]


def _number(value) -> float | None:
    try:
        return float(str(value).split()[0])
    except (ValueError, IndexError):
        return None


def _add_speeds(index: LineIndex, folder: str) -> None:
    for name, key in (("speed_limits", "speed"), ("neighbourhood_speed_limits", "speed_limit")):
        for f in _features(folder, name):
            p = f["properties"]
            speed = _number(p.get(key))
            if speed and p.get("built_status", "Built") == "Built":
                for line in _lines(f["geometry"]):
                    index.add(line, {"speed": speed})


def posted_speed_lookup(folder: str):
    """Most common posted speed along a lat/lon line. Loads speed limits and nothing else."""
    index = LineIndex(LocalProjection(REF_LAT))
    _add_speeds(index, folder)
    if not index.cells:
        return None

    def lookup(coords: list[tuple[float, float]]) -> float | None:
        samples = resample(coords, 25.0)
        pts = [index.proj.xy(lat, lon) for lat, lon, _ in samples]
        votes: Counter = Counter()
        for i, (_, _, w) in enumerate(samples):
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            heading = math.atan2(b[1] - a[1], b[0] - a[0]) if a != b else None
            hit = index.nearest(*pts[i], heading)
            if hit:
                votes[hit[1]["speed"]] += w
        return votes.most_common(1)[0][0] if votes else None

    return lookup


class CityData:
    def __init__(self):
        self.proj = LocalProjection(REF_LAT)
        self.pathways = LineIndex(self.proj)
        self.bikeways = LineIndex(self.proj)
        self.speed = LineIndex(self.proj)
        self.volume = LineIndex(self.proj)

    @classmethod
    def from_folder(cls, folder: str) -> "CityData | None":
        if not os.path.exists(os.path.join(folder, "bikeways.geojson")):
            return None
        c = cls()
        for name in ("pathways", "pathway_connectors"):
            for f in _features(folder, name):
                p = f["properties"]
                if (p.get("life_cycle_status") in ("ACTIVE", "INSTALLED")
                        and p.get("operational") in ("OPEN", None) and p.get("asset_type") != "STAIRS"):
                    for line in _lines(f["geometry"]):
                        c.pathways.add(line, {"material": p.get("material")})
        for f in _features(folder, "bikeways"):
            p = f["properties"]
            level = (p.get("comfort_level") or " ")[0]
            if p.get("status") == "EXISTING" and level in "1234" and p.get("bicycle_class") not in ("DECOMMISSIONED", "TEMPORARY"):
                for line in _lines(f["geometry"]):
                    c.bikeways.add(line, {"level": int(level)})
        _add_speeds(c.speed, folder)
        for year in (2022, 2023, 2024):
            for f in _features(folder, f"traffic_volumes_{year}"):
                volume = _number(f["properties"].get("volume"))
                if volume:
                    for line in _lines(f["geometry"]):
                        c.volume.add(line, {"volume": volume})
        return c

    def classify(self, x: float, y: float, heading: float | None) -> str:
        path = self.pathways.nearest(x, y, heading)
        bike = self.bikeways.nearest(x, y, heading)
        speed = self.speed.nearest(x, y, heading)
        volume = self.volume.nearest(x, y, heading)
        street = min((m[0] for m in (bike, speed, volume) if m), default=None)
        # A centreline next to a side path belongs to the road, not the path.
        if path and (street is None or path[0] <= street):
            return "pathway"
        if bike:
            return f"bikeway_{bike[1]['level']}"
        kmh = speed[1]["speed"] if speed else None
        if (kmh and kmh >= BUSY_SPEED_KMH) or (volume and volume[1]["volume"] >= BUSY_VOLUME):
            return "busy_road"
        if kmh and kmh <= 40:
            return "neighbourhood"
        if kmh:
            return "road_50"
        return "not_rated"

    @staticmethod
    def _on_osm_path(g, lat: float, lon: float, heading: float | None) -> bool:
        """True if the nearest mapped way is a paved off-street path running the same way.

        Only used where the City has no record. A route beside a road matches the
        road, so this credits riding on a path, not passing one.
        """
        near = g.candidate_edges(lat, lon, OSM_PATH_M)
        if not near:
            return False
        e = g.edges[min(near, key=near.get)]
        if e.infra != "pathway" or e.unpaved:
            return False
        if heading is None:
            return True
        x, y = g.proj.xy(lat, lon)
        a, b = min(zip(e.geom, e.geom[1:]), key=lambda s: point_segment_distance(x, y, *g.xy[s[0]], *g.xy[s[1]])[0])
        (ax, ay), (bx, by) = g.xy[a], g.xy[b]
        return _angle_gap(heading, math.atan2(by - ay, bx - ax)) <= MATCH_DEG

    def score_route(self, coords: list[tuple[float, float]], g=None) -> dict:
        """Rate a lat/lon polyline. Unrated distance counts as not comfortable.

        With a graph, paved paths the City doesn't record get their own category.
        `comfortable_pct` stays City-only, so the strict figure is always available.
        """
        samples = resample(coords, SAMPLE_M)
        pts = [self.proj.xy(lat, lon) for lat, lon, _ in samples]
        metres = {c: 0.0 for c in CATEGORIES}
        for i, (lat, lon, w) in enumerate(samples):
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            heading = math.atan2(b[1] - a[1], b[0] - a[0]) if a != b else None
            category = self.classify(*pts[i], heading)
            if category == "not_rated" and g is not None and self._on_osm_path(g, lat, lon, heading):
                category = "osm_path"
            metres[category] += w
        total = sum(metres.values())
        share = lambda names: round(100 * sum(metres[n] for n in names) / total, 1) if total else 0.0
        return {
            "comfortable_pct": share(COMFORTABLE),
            "comfortable_with_paths_pct": share(COMFORTABLE + ("osm_path",)),
            "osm_path_pct": share(("osm_path",)),
            "busy_m": round(sum(metres[n] for n in BUSY)),
            "not_rated_pct": share(("not_rated",)),
            "by_category_m": {k: round(v) for k, v in metres.items()},
        }


@lru_cache(maxsize=1)
def load() -> CityData | None:
    return CityData.from_folder(os.environ.get("RIDE_OPEN_DATA", DEFAULT_DIR))
