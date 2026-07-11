import ast
import json
import os

import pytest

from app.city_data import CityData, posted_speed_lookup
from app.crossings import annotate, find_crossings, summarize_crossings
from app.graph import Edge, Graph
from app.lts import crossing_lts, score
from app.profiles import PROFILES
from app.router import route
from app.service import MOCK_PROFILE, _least_stressful

LAT, LON, DLAT, DLON = 51.0, -114.0, 0.002, 0.004   # about 220 m by 280 m


def road(i, u, v, name="Big Road", speed=60, lanes=6, oneway=False, lts=4):
    return Edge(i, u, v, [u, v], 280, lts, "mixed", "primary", name, True, not oneway, False, 18, i, speed, lanes, oneway)


def street(i, u, v, name="Quiet St"):
    return Edge(i, u, v, [u, v], 220, 1, "shared_low", "residential", name, True, True, False, 18, i, 40, 2, False)


def make(controls=()):
    """Big Road runs east through A-B-C. Quiet St crosses it at B."""
    nodes = [(LAT, LON), (LAT, LON + DLON), (LAT, LON + 2 * DLON), (LAT + DLAT, LON + DLON), (LAT - DLAT, LON + DLON)]
    edges = [road(0, 0, 1), road(1, 1, 2), street(2, 1, 3), street(3, 4, 1)]
    g = Graph(nodes, edges, {}, list(controls))
    annotate(g)
    return g


@pytest.mark.parametrize("speed,lanes,refuge,lts", [
    (40, 2, False, 1), (50, 4, False, 2), (50, 6, False, 4), (60, 2, False, 2), (60, 4, False, 3),
    (70, 2, False, 3), (70, 4, False, 4), (40, 6, True, 2), (50, 6, True, 3), (60, 6, True, 4),
])
def test_crossing_table(speed, lanes, refuge, lts):
    assert crossing_lts(speed, lanes, "none", refuge) == lts


def test_signal_removes_stress_and_beacon_lowers_it():
    assert crossing_lts(70, 6, "signal") == 1
    assert crossing_lts(70, 6, "beacon") == 3
    assert crossing_lts(40, 2, "beacon") == 1


def test_score_records_lanes_and_oneway():
    s = score({"highway": "primary", "maxspeed": "60", "lanes": "3", "oneway": "yes"})
    assert (s.lanes, s.oneway) == (3, True)


def across():
    return [(LAT - DLAT, LON + DLON), (LAT + DLAT, LON + DLON)]


def test_unsignalled_crossing_is_found():
    found = summarize_crossings(find_crossings(make(), across()))
    assert (found["busy_unsignalled"], found["lts4"], found["worst_lts"]) == (1, 1, 4)
    assert found["items"][0]["road"] == "Big Road"
    assert found["items"][0]["control"] == "unknown"


def test_signalled_crossing_is_not_busy():
    found = summarize_crossings(find_crossings(make([(LAT, LON + DLON, "signal")]), across()))
    assert (found["busy_unsignalled"], found["signalled"], found["worst_lts"]) == (0, 1, 1)


def test_beacon_within_range_counts_as_control():
    found = find_crossings(make([(LAT + 0.0002, LON + DLON, "beacon")]), across())
    assert found[0]["control"] == "beacon"
    assert found[0]["lts"] == 3


def test_overpass_has_no_junction_so_is_not_counted():
    mid = LON + 0.5 * DLON
    assert find_crossings(make(), [(LAT - DLAT, mid), (LAT + DLAT, mid)]) == []


def test_bridge_beside_a_junction_is_not_counted():
    # Passes over Big Road 21 m east of the junction at B, clear of the side street.
    east = LON + DLON + 0.0003
    assert find_crossings(make(), [(LAT - DLAT, east), (LAT + DLAT, east)]) == []


def test_riding_along_the_road_is_not_a_crossing():
    assert find_crossings(make(), [(LAT, LON), (LAT, LON + 2 * DLON)]) == []
    beside = LAT + 0.00005
    assert find_crossings(make(), [(beside, LON), (beside, LON + 2 * DLON)]) == []


def test_turning_onto_the_road_is_not_a_crossing():
    assert find_crossings(make(), [(LAT - DLAT, LON + DLON), (LAT, LON + DLON), (LAT, LON + 2 * DLON)]) == []


def test_same_result_for_our_line_and_a_google_style_line():
    g = make()
    offset = [(lat, lon + 0.00004) for lat, lon in across()]
    assert [c["road"] for c in find_crossings(g, across())] == [c["road"] for c in find_crossings(g, offset)]


def test_quiet_road_is_not_counted():
    nodes = [(LAT, LON), (LAT, LON + DLON), (LAT, LON + 2 * DLON), (LAT + DLAT, LON + DLON), (LAT - DLAT, LON + DLON)]
    edges = [street(0, 0, 1, "Calm"), street(1, 1, 2, "Calm"), street(2, 1, 3), street(3, 4, 1)]
    g = Graph(nodes, edges)
    annotate(g)
    assert g.busy_edges == set() and find_crossings(g, across()) == []


def test_divided_road_gets_doubled_lanes_and_refuge():
    gap = 0.0002   # about 22 m between carriageways
    nodes = [(LAT, LON), (LAT, LON + DLON), (LAT, LON + 2 * DLON),
             (LAT + gap, LON), (LAT + gap, LON + DLON), (LAT + gap, LON + 2 * DLON),
             (LAT + DLAT, LON + DLON), (LAT - DLAT, LON + DLON)]
    edges = [road(0, 0, 1, lanes=3, oneway=True), road(1, 1, 2, lanes=3, oneway=True),
             road(2, 5, 4, lanes=3, oneway=True), road(3, 4, 3, lanes=3, oneway=True),
             street(4, 7, 1), street(5, 1, 4), street(6, 4, 6)]
    g = Graph(nodes, edges)
    annotate(g)
    found = find_crossings(g, [(LAT - DLAT, LON + DLON), (LAT + DLAT, LON + DLON)])
    assert len(found) == 1          # one road, not one per carriageway
    assert found[0]["lts"] == 4     # 6 lanes at 60 km/h with a refuge


def crossing_grid(controls):
    """Big Road runs east. Quiet streets cross it at B (col 1) and D (col 2), linked north and south."""
    nodes = [(LAT, LON), (LAT, LON + DLON), (LAT, LON + 2 * DLON), (LAT, LON + 3 * DLON),
             (LAT - DLAT, LON + DLON), (LAT - DLAT, LON + 2 * DLON),
             (LAT + DLAT, LON + DLON), (LAT + DLAT, LON + 2 * DLON)]
    edges = [road(0, 0, 1), road(1, 1, 2), road(2, 2, 3),
             street(3, 4, 1, "B South"), street(4, 1, 6, "B North"),
             street(5, 5, 2, "D South"), street(6, 2, 7, "D North"),
             street(7, 4, 5, "South Link"), street(8, 6, 7, "North Link")]
    g = Graph(nodes, edges, {}, list(controls))
    annotate(g)
    return g


def trip_names(g, profile):
    legs = route(g, g.snap(LAT - DLAT, LON + DLON), g.snap(LAT + DLAT, LON + DLON), profile)
    return {g.edges[l.edge_id].name for l in legs if l.length_m > 0}


def test_router_detours_to_a_signalled_crossing():
    g = crossing_grid([(LAT, LON + 2 * DLON, "signal")])
    assert g.crossings[1] == 4 and 2 not in g.crossings
    assert "D North" in trip_names(g, PROFILES["comfortable"])


def test_stress_blind_router_ignores_the_crossing():
    g = crossing_grid([(LAT, LON + 2 * DLON, "signal")])
    assert "B North" in trip_names(g, MOCK_PROFILE)


def test_router_takes_the_only_crossing_when_there_is_no_better_one():
    assert "B North" in trip_names(crossing_grid([]), PROFILES["comfortable"])


def test_router_modules_never_use_validation_data():
    root = os.path.join(os.path.dirname(__file__), "..", "app")
    for name in ("lts.py", "profiles.py", "router.py"):
        tree = ast.parse(open(os.path.join(root, name)).read())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            assert not any("city_data" in n for n in names), name


def write_layer(folder, name, features):
    with open(os.path.join(folder, f"{name}.geojson"), "w") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f)


def line(lat, props):
    return {"type": "Feature", "properties": props,
            "geometry": {"type": "MultiLineString", "coordinates": [[[LON, lat], [LON + DLON, lat]]]}}


@pytest.fixture()
def city(tmp_path):
    folder = str(tmp_path)
    write_layer(folder, "bikeways", [line(LAT + 0.001, {"comfort_level": "1 - Protected Lane", "status": "EXISTING"}),
                                     line(LAT + 0.002, {"comfort_level": "4 - Major Street", "status": "EXISTING"}),
                                     line(LAT + 0.003, {"comfort_level": "1 - Protected Lane", "status": "INACTIVE"})])
    write_layer(folder, "pathways", [line(LAT + 0.004, {"life_cycle_status": "ACTIVE", "operational": "OPEN"}),
                                     line(LAT + 0.005, {"life_cycle_status": "PLANNED", "operational": "OPEN"})])
    write_layer(folder, "speed_limits", [line(LAT + 0.006, {"speed": "70"}), line(LAT + 0.007, {"speed": "50"})])
    write_layer(folder, "neighbourhood_speed_limits", [line(LAT + 0.008, {"speed_limit": "40 km/h", "built_status": "Built"})])
    write_layer(folder, "traffic_volumes_2024", [line(LAT + 0.009, {"volume": "30000.0"})])
    return CityData.from_folder(folder), folder


def rated(c, offset):
    return c.score_route([(LAT + offset, LON), (LAT + offset, LON + DLON)])


@pytest.mark.parametrize("offset,category", [
    (0.001, "bikeway_1"), (0.002, "bikeway_4"), (0.004, "pathway"), (0.006, "busy_road"),
    (0.007, "road_50"), (0.008, "neighbourhood"), (0.009, "busy_road"), (0.003, "not_rated"), (0.005, "not_rated"), (0.02, "not_rated"),
])
def test_yardstick_categories(city, offset, category):
    assert max(rated(city[0], offset)["by_category_m"].items(), key=lambda kv: kv[1])[0] == category


def test_unrated_distance_counts_against_comfort(city):
    assert rated(city[0], 0.02)["comfortable_pct"] == 0.0
    assert rated(city[0], 0.02)["not_rated_pct"] == 100.0
    assert rated(city[0], 0.001)["comfortable_pct"] == 100.0


def path_graph(infra="pathway", unpaved=False, lat=LAT + 0.02):
    edge = Edge(0, 0, 1, [0, 1], 280, 1, infra, "cycleway", "Path", True, True, unpaved, 18, 1)
    return Graph([(lat, LON), (lat, LON + DLON)], [edge])


def test_paved_path_the_city_lacks_gets_its_own_category(city):
    c = city[0]
    scored = c.score_route([(LAT + 0.02, LON), (LAT + 0.02, LON + DLON)], path_graph())
    assert scored["not_rated_pct"] == 0.0 and scored["osm_path_pct"] == 100.0
    assert scored["comfortable_with_paths_pct"] == 100.0
    assert scored["comfortable_pct"] == 0.0     # the strict City-only figure never changes


@pytest.mark.parametrize("graph", [path_graph(unpaved=True), path_graph(infra="sidewalk")])
def test_unpaved_paths_and_sidewalks_get_no_path_credit(city, graph):
    scored = city[0].score_route([(LAT + 0.02, LON), (LAT + 0.02, LON + DLON)], graph)
    assert scored["osm_path_pct"] == 0.0 and scored["not_rated_pct"] == 100.0


def test_city_rating_wins_over_path_credit(city):
    scored = city[0].score_route([(LAT + 0.001, LON), (LAT + 0.001, LON + DLON)], path_graph(lat=LAT + 0.001))
    assert scored["osm_path_pct"] == 0.0 and scored["by_category_m"]["bikeway_1"] > 0


def test_route_beside_a_road_gets_no_path_credit(city):
    nodes = [(LAT + 0.02, LON), (LAT + 0.02, LON + DLON), (LAT + 0.02001, LON), (LAT + 0.02001, LON + DLON)]
    edges = [road(0, 0, 1), Edge(1, 2, 3, [2, 3], 280, 1, "pathway", "cycleway", "Path", True, True, False, 18, 2)]
    scored = city[0].score_route([(LAT + 0.02, LON), (LAT + 0.02, LON + DLON)], Graph(nodes, edges))
    assert scored["osm_path_pct"] == 0.0


def test_cross_street_does_not_match_by_bearing(city):
    c = city[0]
    assert c.bikeways.nearest(*c.proj.xy(LAT + 0.001, LON + DLON / 2), heading=1.5708) is None


def test_posted_speed_lookup_uses_only_speed_limits(city):
    lookup = posted_speed_lookup(city[1])
    assert lookup([(LAT + 0.006, LON), (LAT + 0.006, LON + DLON)]) == 70
    assert lookup([(LAT + 0.001, LON), (LAT + 0.001, LON + DLON)]) is None


def test_best_google_option_uses_city_data_first():
    s = lambda pct, m: {"low_stress_pct": pct, "distance_m": m}
    a = lambda pct: {"independent": {"comfortable_with_paths_pct": pct}}
    assert _least_stressful([s(95.0, 100), s(60.0, 500)], [a(40.0), a(80.0)]) == 1
    assert _least_stressful([s(60.0, 100), s(95.0, 500)], [a(50.0), a(50.0)]) == 1
