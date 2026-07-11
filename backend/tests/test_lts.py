import pytest

from app.lts import score


@pytest.mark.parametrize("tags,lts,infra", [
    ({"highway": "cycleway"}, 1, "pathway"),
    ({"highway": "footway", "bicycle": "yes"}, 1, "pathway"),
    ({"highway": "path"}, 1, "pathway"),
    ({"highway": "residential"}, 1, "shared_low"),                       # Calgary 40 km/h default
    ({"highway": "residential", "maxspeed": "50"}, 2, "shared_low"),
    ({"highway": "tertiary"}, 3, "mixed"),
    ({"highway": "primary", "maxspeed": "60", "lanes": "4"}, 4, "mixed"),
    ({"highway": "secondary", "cycleway": "track"}, 1, "protected"),
    ({"highway": "primary", "cycleway:right": "separate"}, 1, "protected"),
    ({"highway": "secondary", "maxspeed": "50", "lanes": "2", "cycleway": "lane"}, 2, "painted_lane"),
    ({"highway": "secondary", "maxspeed": "50", "lanes": "4", "cycleway": "lane"}, 3, "painted_lane"),
    ({"highway": "primary", "maxspeed": "70", "cycleway": "lane"}, 4, "painted_lane"),
    ({"highway": "living_street"}, 1, "shared_low"),
    ({"highway": "footway", "footway": "sidewalk"}, 2, "sidewalk"),
    ({"highway": "footway", "footway": "crossing"}, 1, "sidewalk"),
    ({"highway": "footway"}, 1, "sidewalk"),
    ({"highway": "footway", "footway": "sidewalk", "bicycle": "yes"}, 1, "pathway"),
    ({"highway": "footway", "footway": "sidewalk", "bicycle": "dismount"}, 3, "sidewalk"),
    ({"highway": "cycleway", "bicycle": "dismount"}, 3, "sidewalk"),
    ({"highway": "service"}, 1, "shared_low"),
    ({"highway": "service", "service": "alley"}, 1, "shared_low"),
    ({"highway": "service", "service": "parking_aisle"}, 3, "mixed"),
    ({"highway": "service", "service": "driveway"}, 3, "mixed"),
    ({"highway": "service", "service": "drive-through"}, 3, "mixed"),
])
def test_lts_levels(tags, lts, infra):
    s = score(tags)
    assert s.routable
    assert (s.lts, s.infra) == (lts, infra)


@pytest.mark.parametrize("tags", [
    {"highway": "motorway"},
    {"highway": "trunk"},
    {"highway": "residential", "bicycle": "no"},
    {"highway": "service", "access": "private"},
    {"highway": "construction"},
    {"building": "yes"},
])
def test_not_bikeable(tags):
    assert not score(tags).routable


def test_dismount_is_walking_pace():
    assert score({"highway": "footway", "bicycle": "dismount"}).bike_speed_kmh == 5.0


def test_oneway_and_contraflow():
    s = score({"highway": "residential", "oneway": "yes"})
    assert s.fwd and not s.back
    s = score({"highway": "residential", "oneway": "yes", "oneway:bicycle": "no"})
    assert s.fwd and s.back
    s = score({"highway": "residential", "oneway": "-1"})
    assert not s.fwd and s.back


def test_mph_and_unpaved():
    s = score({"highway": "tertiary", "maxspeed": "25 mph"})
    assert 39 < s.speed_kmh < 41
    s = score({"highway": "path", "surface": "gravel"})
    assert s.unpaved and s.bike_speed_kmh < 18
