import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "benchmark", os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark.py"))
bm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bm)


def row(o, x, err=""):
    return {"origin": "A", "destination": "B", "provider": "google", "error": err,
            "ours_km": o[0], "ours_min": 10, "ours_low_pct": o[1], "ours_lts1_pct": 80.0,
            "ours_lts4_m": o[2], "ours_gaps": 0,
            "ext_km": x[0], "ext_min": 8, "ext_low_pct": x[1], "ext_lts1_pct": 40.0,
            "ext_lts4_m": x[2], "ext_gaps": 2,
            "ext_unmatched_pct": 1.0, "ext_options": 3, "default_km": 4.0, "default_min": 7,
            "default_low_pct": 50.0, "default_lts4_m": 1200, "ours_city_pct": 75.0, "ext_city_pct": 55.0,
            "ours_with_paths_pct": 85.0, "ext_with_paths_pct": 60.0,
            "ours_busy_m": 100, "ext_busy_m": 900, "ours_not_rated_pct": 10.0, "ext_not_rated_pct": 5.0,
            "ours_crossings": 1, "ext_crossings": 4, "ours_crossings_lts4": 0, "ext_crossings_lts4": 2}


def test_pairs_within_range():
    ps = list(bm.pairs(1.5, 15))
    assert len(ps) > 100
    assert all(1.5 <= p[4] <= 15 for p in ps)


def test_long_trips_are_separate_from_standard_set():
    assert not set(bm.LONG_PLACES) & set(bm.PLACES)
    assert not any("Chestermere" in (p[0], p[2]) for p in bm.pairs(1.5, 15))
    long_trips = list(bm.pairs(15, 40, {**bm.PLACES, **bm.LONG_PLACES}))
    assert all(15 <= p[4] <= 40 for p in long_trips)
    assert any({p[0], p[2]} == {"Morley Trail", "Chestermere"} for p in long_trips)


def test_report_text():
    md = bm.report([row((5.5, 95, 0), (5.0, 60, 900)), row((3.3, 90, 0), (3.0, 70, 100)),
                    {"origin": "X", "destination": "Y", "error": "boom"}], "comfortable")
    assert "Ride Calgary vs Google Maps" in md
    assert "trips: **2** (failed: 1)" in md
    assert "**1/2** external routes" in md
    assert "| 92.5% | 65.0% |" in md
    assert "| 80.0% | 40.0% |" in md
    assert "median 3 options" in md
    assert "| Comfortable share (City data only) | 75.0% | 55.0% |" in md
    assert "paved paths the City lacks) | 85.0% | 60.0% |" in md
    assert "| Unsignalled busy-road crossings | 1.0 | 4.0 |" in md
    assert "Ride Calgary 0/2, Google Maps 2/2" in md
    assert "Time (min)" not in md
    assert md.index("Comfortable share") < md.index("Low-stress share")
    assert "median 4.0 km, 50.0% low-stress, 1200.0 m on LTS 4" in md


def test_csv_has_no_route_geometry():
    assert not any(c in ("lat", "lon", "coordinates", "polyline", "items") for c in bm.COLS)


def test_lts1_pct_ignores_unmatched_distance():
    assert bm.lts1_pct({"by_lts_m": {"1": 300, "2": 100, "3": 100, "4": 0}}) == 60.0
    assert bm.lts1_pct({"by_lts_m": {"1": 0, "2": 0, "3": 0, "4": 0}}) == 0.0
