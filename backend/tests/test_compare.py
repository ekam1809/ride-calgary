import io
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from app import polyline, service
from app.matching import match
from app.metrics import summarize
from tests.conftest import pt, pts


def test_polyline_roundtrip():
    coords = [(51.04512, -114.06321), (51.05, -114.07), (51.0377, -114.1)]
    enc = polyline.encode(coords)
    assert polyline.decode(enc) == coords
    # Google's documented example
    assert polyline.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_matching_prefers_road_over_parallel_sidewalk(g):
    # A "Google" line straight down the centre of Centre Ave (LTS 4)
    line = [pt(4, 1), pt(4, 9)]
    s = summarize(match(g, line))
    assert s["unmatched_pct"] == 0
    assert s["by_lts_m"]["4"] > 0.9 * s["distance_m"]


def test_matching_reports_unmatched(g):
    # A line far outside the network
    s = summarize(match(g, [(51.2, -114.3), (51.201, -114.3)]))
    assert s["unmatched_pct"] == 100.0
    assert s["low_stress_pct"] is None


def test_compare_uses_mock_without_key(graph_file):
    r = service.compare(pts(0, 1), pts(6, 10), "comfortable")
    assert r["external"]["provider"] == "mock"
    assert "MOCK" in r["external"]["note"]
    assert r["ours"]["summary"]["low_stress_pct"] > r["external"]["summary"]["low_stress_pct"]
    assert r["diff"]["lts4_m"] < 0


def test_bad_requests(graph_file):
    with pytest.raises(service.BadRequest):
        service.plan("nonsense", pts(1, 1))
    with pytest.raises(service.BadRequest):
        service.plan(pts(0, 1), pts(6, 10), "rocket")
    with pytest.raises(service.BadRequest):
        service.plan("49.0,-100.0", pts(6, 10))   # nowhere near the network


def test_google_error_with_key_is_reported(graph_file, monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake")
    from app import google_routes

    def boom(*a, **k):
        raise google_routes.GoogleError("offline")
    monkeypatch.setattr(google_routes, "fetch_bike_routes", boom)
    with pytest.raises(service.BadRequest):
        service.compare(pts(0, 1), pts(6, 10))
    monkeypatch.setenv("ALLOW_MOCK_ON_ERROR", "1")
    assert service.compare(pts(0, 1), pts(6, 10))["external"]["provider"] == "mock"


def test_google_geometry_hidden_by_default(graph_file, monkeypatch):
    from app import google_routes
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake")
    fake = google_routes.ExternalRoute("google", [pt(0, 1), pt(4, 2), pt(4, 10), pt(6, 10)], 2500, 600)
    monkeypatch.setattr(google_routes, "fetch_bike_routes", lambda *a, **k: [fake])
    r = service.compare(pts(0, 1), pts(6, 10))
    assert r["external"]["provider"] == "google"
    assert r["external"]["coordinates"] is None
    assert r["external"]["summary"]["lts4_m"] > 1000
    monkeypatch.setenv("SHOW_GOOGLE_GEOMETRY", "1")
    assert service.compare(pts(0, 1), pts(6, 10))["external"]["coordinates"]


def test_compares_against_googles_least_stressful_option(graph_file, monkeypatch):
    from app import google_routes
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "fake")
    calm = [(lat, lon) for lon, lat in service.plan(pts(0, 1), pts(6, 10))["coordinates"]]
    busy = google_routes.ExternalRoute("google", [pt(0, 1), pt(4, 2), pt(4, 10), pt(6, 10)], 2500, 600)
    quiet = google_routes.ExternalRoute("google", calm, 3000, 800)
    monkeypatch.setattr(google_routes, "fetch_bike_routes", lambda *a, **k: [busy, quiet])

    ext = service.compare(pts(0, 1), pts(6, 10))["external"]

    assert ext["summary"]["lts4_m"] == 0
    assert [o["is_default"] for o in ext["options"]] == [True, False]
    assert [o["is_compared"] for o in ext["options"]] == [False, True]
    assert ext["options"][0]["lts4_m"] > 1000


def test_least_stressful_breaks_ties_by_distance_and_handles_unscored():
    s = lambda pct, m: {"low_stress_pct": pct, "distance_m": m}
    assert service._least_stressful([s(70.0, 100), s(90.0, 500), s(90.0, 400), s(None, 1)]) == 2


def test_google_request_asks_for_every_option(monkeypatch):
    from app import google_routes
    seen = {}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        seen["body"] = json.loads(req.data)
        line = polyline.encode([(51.0, -114.0), (51.1, -114.1)])
        route = {"distanceMeters": 1000, "duration": "60s", "polyline": {"encodedPolyline": line}}
        return Reply(json.dumps({"routes": [route, {**route, "distanceMeters": 2000}]}).encode())

    monkeypatch.setattr(google_routes.urllib.request, "urlopen", fake_urlopen)
    routes = google_routes.fetch_bike_routes((51.0, -114.0), (51.1, -114.1), key="fake")

    assert seen["body"]["computeAlternativeRoutes"] is True
    assert [r.distance_m for r in routes] == [1000, 2000]


def test_devserver_end_to_end(graph_file):
    from app.devserver import Handler
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        h = json.load(urllib.request.urlopen(base + "/api/health"))
        assert h["graph_loaded"] and not h["google_configured"]
        r = json.load(urllib.request.urlopen(f"{base}/api/compare?from={pts(0, 1)}&to={pts(6, 10)}"))
        assert r["ours"]["segments"]["features"]
        n = json.load(urllib.request.urlopen(base + "/api/network"))
        assert len(n["features"]) > 50
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(base + "/api/route?from=1,1")
        assert ei.value.code == 400
    finally:
        srv.shutdown()
