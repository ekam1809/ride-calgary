"""Google Maps Routes API client (bicycle mode).

Terms-of-service guardrails (Google Maps Platform):
  * Results are scored on the fly and NOT written to disk or a database.
  * Google route geometry is only drawn on our MapLibre map when
    SHOW_GOOGLE_GEOMETRY=1 is set — check the current Google Maps Platform
    terms before turning that on for a public deployment.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import urllib.error
import urllib.request

from . import polyline

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"


@dataclass
class ExternalRoute:
    provider: str             # "google" | "mock"
    coords: list[tuple[float, float]]   # lat, lon
    distance_m: float
    duration_s: float


class GoogleError(Exception):
    pass


def api_key() -> str | None:
    return os.environ.get("GOOGLE_MAPS_API_KEY") or None


def fetch_bike_routes(o: tuple[float, float], d: tuple[float, float], key: str | None = None, timeout: float = 15) -> list[ExternalRoute]:
    """All of Google's options for a trip, with its default route first."""
    key = key or api_key()
    if not key:
        raise GoogleError("GOOGLE_MAPS_API_KEY is not set")
    body = {
        "origin": {"location": {"latLng": {"latitude": o[0], "longitude": o[1]}}},
        "destination": {"location": {"latLng": {"latitude": d[0], "longitude": d[1]}}},
        "travelMode": "BICYCLE",
        "computeAlternativeRoutes": True,
        "languageCode": "en-CA",
        "units": "METRIC",
    }
    req = urllib.request.Request(
        ROUTES_URL, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELD_MASK},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise GoogleError(f"Routes API HTTP {e.code}: {e.read()[:300]!r}") from e
    except urllib.error.URLError as e:
        raise GoogleError(f"Routes API unreachable: {e.reason}") from e
    routes = data.get("routes") or []
    if not routes:
        raise GoogleError("Routes API returned no bicycle route")
    return [
        ExternalRoute(
            provider="google",
            coords=polyline.decode(r["polyline"]["encodedPolyline"]),
            distance_m=float(r.get("distanceMeters", 0)),
            duration_s=float(str(r.get("duration", "0s")).rstrip("s") or 0),
        )
        for r in routes
    ]
