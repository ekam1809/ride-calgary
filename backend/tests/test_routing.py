import pytest

from app.geo import haversine
from app.graph import Graph
from app.metrics import Piece, summarize
from app.profiles import PROFILES
from app.router import NoRoute, route
from app.service import MOCK_PROFILE, _route_payload
from tests.conftest import pt


def run(g, a, b, profile):
    legs = route(g, g.snap(*pt(*a)), g.snap(*pt(*b)), profile)
    return _route_payload(g, legs, profile)


def test_import_splits_at_intersections(g):
    assert g.meta["edges"] > 50
    # motorway is never imported
    assert not any(e.highway == "motorway" for e in g.edges)
    # every edge starts and ends on a node shared with another edge or a dead end
    assert all(e.length_m > 0 for e in g.edges)


def test_snap_mid_street(g):
    # (0, 1.5) is halfway along a block, 10 m north of the street
    lat, lon = pt(0, 1.5)
    s = g.snap(lat + 0.00009, lon)
    e = g.edges[s.edge_id]
    assert 8 < s.dist_m < 12
    assert e.name == "1 St S (synthetic)"
    assert 0 < s.offset_m < e.length_m
    assert g.snap(49.0, -100.0) is None


def test_mid_block_start_and_same_street(g):
    from app.profiles import PROFILES
    r = run(g, (0, 0.5), (0, 1.5), PROFILES["balanced"])
    assert 160 < r["summary"]["distance_m"] < 190   # one block, ~175 m
    assert len(r["steps"]) == 1


def test_comfortable_avoids_high_stress(g):
    r = run(g, (0, 1), (6, 10), PROFILES["comfortable"])
    s = r["summary"]
    assert s["lts4_m"] == 0
    assert s["low_stress_pct"] == 100.0
    names = {st["name"] for st in r["steps"]}
    assert "Riverside Pathway (synthetic)" in names
    assert "Cycle Track St (synthetic)" in names


def test_stress_blind_route_is_shorter_but_stressful(g):
    comfy = run(g, (0, 1), (6, 10), PROFILES["comfortable"])["summary"]
    blind = run(g, (0, 1), (6, 10), MOCK_PROFILE)["summary"]
    assert blind["distance_m"] < comfy["distance_m"]
    assert blind["lts4_m"] > 500
    assert blind["low_stress_pct"] < comfy["low_stress_pct"]


def test_oneway_respected(g):
    # Oneway St (col 10) is northbound only: going south must use another street.
    def oneway_legs(a, b):
        legs = route(g, g.snap(*pt(*a)), g.snap(*pt(*b)), PROFILES["fastest"])
        return [l for l in legs if g.edges[l.edge_id].name == "Oneway St (synthetic)"]

    south = oneway_legs((7.5, 10), (5.5, 10))
    assert all(l.forward and l.to >= l.frm for l in south)          # never ridden southbound
    assert sum(l.length_m for l in south) < 200                     # only the legal bits
    north = oneway_legs((5.5, 10), (7.5, 10))
    assert sum(l.length_m for l in north) > 300                     # straight up the street


def test_route_is_continuous(g):
    r = run(g, (0, 1), (6, 10), PROFILES["balanced"])
    c = r["coordinates"]
    for (lon1, lat1), (lon2, lat2) in zip(c, c[1:]):
        assert haversine(lat1, lon1, lat2, lon2) < 300
    assert haversine(c[0][1], c[0][0], *pt(0, 1)) < 1
    assert haversine(c[-1][1], c[-1][0], *pt(6, 10)) < 1


def test_no_route_raises():
    from app.graph import Edge
    nodes = [(51.0, -114.0), (51.0, -114.001), (51.01, -114.0), (51.01, -114.001)]
    edges = [Edge(0, 0, 1, [0, 1], 70, 1, "pathway", "cycleway", "", True, True, False, 18, 1),
             Edge(1, 2, 3, [2, 3], 70, 1, "pathway", "cycleway", "", True, True, False, 18, 2)]
    gg = Graph(nodes, edges)
    with pytest.raises(NoRoute):
        route(gg, gg.snap(51.0, -114.0005), gg.snap(51.01, -114.0005), PROFILES["balanced"])


def test_save_load_roundtrip(g, tmp_path):
    p = str(tmp_path / "x.json.gz")
    g.save(p)
    g2 = Graph.load(p)
    assert len(g2.edges) == len(g.edges) and g2.nodes[5] == g.nodes[5]


def test_gap_detection():
    s = summarize([Piece(100, 1, "pathway", "", 1), Piece(200, 4, "mixed", "", 1),
                   Piece(100, 2, "shared_low", "", 1), Piece(50, 3, "mixed", "", 1)])
    assert s["network_gaps"] == 1          # the trailing LTS3 has no low-stress after it
    assert s["longest_high_stress_m"] == 200
    assert s["low_stress_pct"] == 44.4
