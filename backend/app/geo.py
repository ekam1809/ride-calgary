"""Small geometry helpers (stdlib only)."""
from __future__ import annotations

import math

EARTH_R = 6_371_008.8  # metres


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(a))


class LocalProjection:
    """Equirectangular projection around a reference latitude.

    Accurate to well under 1% across a city the size of Calgary, which is
    plenty for snapping points to streets.
    """

    def __init__(self, ref_lat: float):
        self.kx = math.cos(math.radians(ref_lat)) * math.pi * EARTH_R / 180.0
        self.ky = math.pi * EARTH_R / 180.0

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return lon * self.kx, lat * self.ky


def point_segment_distance(px, py, ax, ay, bx, by) -> tuple[float, float]:
    """Distance from P to segment AB, plus the projection parameter t in [0,1]."""
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    if seg2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), t


def resample(coords: list[tuple[float, float]], step_m: float) -> list[tuple[float, float, float]]:
    """Resample a lat/lon polyline every ~step_m metres.

    Returns (lat, lon, weight_m) where weight_m is the length of line that
    each sample represents, so summing weights gives the line length.
    """
    out: list[tuple[float, float, float]] = []
    for (lat1, lon1), (lat2, lon2) in zip(coords, coords[1:]):
        d = haversine(lat1, lon1, lat2, lon2)
        if d == 0:
            continue
        n = max(1, math.ceil(d / step_m))
        w = d / n
        for i in range(n):
            f = (i + 0.5) / n
            out.append((lat1 + (lat2 - lat1) * f, lon1 + (lon2 - lon1) * f, w))
    return out
