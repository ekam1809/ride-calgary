"""Framework-free request handlers, shared by the FastAPI app and the dev server."""
from __future__ import annotations

import os
from functools import lru_cache

from . import city_data, google_routes
from .crossings import find_crossings, summarize_crossings
from .geo import haversine
from .graph import Graph
from .matching import match
from .metrics import Piece, merge_pieces, summarize
from .profiles import PROFILES, Profile
from .router import NoRoute, route

DEFAULT_GRAPH = os.path.join(os.path.dirname(__file__), "..", "data", "calgary.graph.json.gz")

# Stand-in for Google when no API key is configured: the shortest-time bike
# route that ignores traffic stress. Clearly labelled "mock" everywhere.
MOCK_PROFILE = Profile("mock", "Mock Google (stress-blind shortest time)",
                       lts_mult={1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}, sidewalk_mult=3.0)


class BadRequest(Exception):
    pass


@lru_cache(maxsize=1)
def graph() -> Graph:
    path = os.environ.get("RIDE_GRAPH", DEFAULT_GRAPH)
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Graph not found at {path}. Build it with scripts/build_graph.py "
            "(see README) or set RIDE_GRAPH.")
    return Graph.load(path)


def _flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")


def parse_point(s: str) -> tuple[float, float]:
    try:
        lat, lon = (float(x) for x in s.split(","))
    except Exception as e:
        raise BadRequest(f"bad point {s!r}; expected 'lat,lon'") from e
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadRequest(f"point out of range: {s!r}")
    return lat, lon


def _snap(g: Graph, p: tuple[float, float]):
    s = g.snap(*p, max_m=500)
    if s is None:
        raise BadRequest(f"no bikeable street within 500 m of {p[0]:.5f},{p[1]:.5f}")
    return s


def _assess(g: Graph, coords: list[tuple[float, float]], summary: dict) -> dict:
    """Judgements that don't rest on the stress scale the router minimises."""
    city = city_data.load()
    crossings = summarize_crossings(find_crossings(g, coords))
    street = max((int(k) for k, v in summary["by_lts_m"].items() if v > 0), default=1)
    return {
        "independent": city.score_route(coords, g) if city else None,
        "crossings": crossings,
        "worst_lts": max(street, crossings["worst_lts"]),
    }


def _route_payload(g: Graph, legs, profile: Profile) -> dict:
    pieces, feats, coords = [], [], []
    for leg in legs:
        e = g.edges[leg.edge_id]
        length = leg.length_m
        secs = length / (e.bike_speed_kmh / 3.6)
        pieces.append(Piece(length, e.lts, e.infra, e.name, secs))
        line = g.sub_coords(e, leg.frm, leg.to)
        coords.extend(line if not coords else line[1:])
        feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": line},
            "properties": {"lts": e.lts, "infra": e.infra, "name": e.name, "length_m": round(length)},
        })
    return {
        "profile": profile.name,
        "profile_label": profile.label,
        "summary": summarize(pieces),
        "steps": [
            {"name": p.name or p.infra.replace("_", " "), "infra": p.infra, "lts": p.lts, "length_m": round(p.length_m)}
            for p in merge_pieces(pieces)
        ],
        "segments": {"type": "FeatureCollection", "features": feats},
        "coordinates": coords,
    }


def plan(origin: str, dest: str, profile_name: str = "comfortable") -> dict:
    if profile_name not in PROFILES:
        raise BadRequest(f"unknown profile {profile_name!r}; choose from {sorted(PROFILES)}")
    g = graph()
    o, d = parse_point(origin), parse_point(dest)
    p = PROFILES[profile_name]
    try:
        legs = route(g, _snap(g, o), _snap(g, d), p)
    except NoRoute as e:
        raise BadRequest(str(e)) from e
    return _route_payload(g, legs, p)


def compare(origin: str, dest: str, profile_name: str = "comfortable") -> dict:
    g = graph()
    ours = plan(origin, dest, profile_name)
    ours["assessment"] = _assess(g, [(lat, lon) for lon, lat in ours["coordinates"]], ours["summary"])
    o, d = parse_point(origin), parse_point(dest)

    note = None
    try:
        routes = google_routes.fetch_bike_routes(o, d)
        scored = [summarize(match(g, r.coords, r.duration_s)) for r in routes]
        assessed = [_assess(g, r.coords, s) for r, s in zip(routes, scored)]
        best = _least_stressful(scored, assessed)
        theirs, assessment = scored[best], assessed[best]
        options = [_option(s, a, i, best) for i, (s, a) in enumerate(zip(scored, assessed))]
        provider = "google"
        coords = [[lon, lat] for lat, lon in routes[best].coords]
    except google_routes.GoogleError as e:
        if google_routes.api_key() and not _flag("ALLOW_MOCK_ON_ERROR"):
            raise BadRequest(f"Google request failed: {e}") from e
        note = f"Using MOCK Google route ({e}). Numbers below are NOT Google's."
        legs = route(g, _snap(g, o), _snap(g, d), MOCK_PROFILE)
        mock = _route_payload(g, legs, MOCK_PROFILE)
        theirs = mock["summary"]
        assessment = _assess(g, [(lat, lon) for lon, lat in mock["coordinates"]], theirs)
        options = [_option(theirs, assessment, 0, 0)]
        provider = "mock"
        coords = mock["coordinates"]

    show_geom = provider == "mock" or _flag("SHOW_GOOGLE_GEOMETRY")
    return {
        "origin": o, "destination": d,
        "straight_line_m": round(haversine(*o, *d)),
        "ours": ours,
        "external": {
            "provider": provider,
            "summary": theirs,
            "assessment": assessment,
            "coordinates": coords if show_geom else None,
            "options": options,
            "note": note,
        },
        "diff": _diff(ours["summary"], theirs),
    }


def _least_stressful(summaries: list[dict], assessments: list[dict] | None = None) -> int:
    """Index of the fairest route to compare against: most comfortable independently, then our scale, then shortest."""
    def city(i: int) -> float:
        rated = assessments[i]["independent"] if assessments else None
        return rated["comfortable_with_paths_pct"] if rated else 0.0

    return min(range(len(summaries)),
               key=lambda i: (-city(i), -(summaries[i]["low_stress_pct"] or 0), summaries[i]["distance_m"]))


def _option(summary: dict, assessment: dict, index: int, compared: int) -> dict:
    keys = ("distance_m", "duration_s", "low_stress_pct", "high_stress_m", "lts4_m")
    rated = assessment["independent"]
    return {
        **{k: summary[k] for k in keys},
        "comfortable_pct": rated["comfortable_pct"] if rated else None,
        "comfortable_with_paths_pct": rated["comfortable_with_paths_pct"] if rated else None,
        "busy_m": rated["busy_m"] if rated else None,
        "busy_crossings": assessment["crossings"]["busy_unsignalled"],
        "is_default": index == 0,
        "is_compared": index == compared,
    }


def _diff(a: dict, b: dict) -> dict:
    out = {}
    for k in ("distance_m", "high_stress_m", "lts4_m", "longest_high_stress_m", "network_gaps"):
        out[k] = (a[k] or 0) - (b[k] or 0)
    if a["low_stress_pct"] is not None and b["low_stress_pct"] is not None:
        out["low_stress_pct"] = round(a["low_stress_pct"] - b["low_stress_pct"], 1)
    return out


def network(bbox: str | None = None) -> dict:
    g = graph()
    box = None
    if bbox:
        try:
            box = tuple(float(x) for x in bbox.split(","))
            assert len(box) == 4
        except Exception as e:
            raise BadRequest("bbox must be min_lon,min_lat,max_lon,max_lat") from e
    return g.to_geojson(box)


def health() -> dict:
    try:
        g = graph()
        info = {"graph": g.meta, "graph_loaded": True}
    except FileNotFoundError as e:
        info = {"graph_loaded": False, "error": str(e)}
    return {
        "ok": True,
        **info,
        "profiles": {k: p.label for k, p in PROFILES.items()},
        "google_configured": bool(google_routes.api_key()),
        "show_google_geometry": _flag("SHOW_GOOGLE_GEOMETRY"),
    }
