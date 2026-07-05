"""Level of Traffic Stress (LTS) scoring from OpenStreetMap tags.

Adapted from Mekuria, Furth & Nixon (2012) and Furth's 2017 revision, with
Calgary defaults. LTS 1 = comfortable for almost anyone (incl. kids),
LTS 2 = most adults, LTS 3 = confident riders, LTS 4 = strong & fearless only.

This scores *segments* only. Intersection/crossing stress is a planned
extension (see docs/LTS.md).
"""
from __future__ import annotations

from dataclasses import dataclass
import re

# Calgary posted-speed defaults when maxspeed is missing (km/h).
# Calgary moved residential streets to 40 km/h in 2021.
DEFAULT_SPEED = {
    "living_street": 20,
    "service": 20,
    "residential": 40,
    "unclassified": 40,
    "tertiary": 50,
    "tertiary_link": 50,
    "secondary": 50,
    "secondary_link": 50,
    "primary": 60,
    "primary_link": 50,
    "trunk": 80,
    "trunk_link": 60,
}

# Typical total lane counts when `lanes` is missing.
DEFAULT_LANES = {
    "residential": 2, "unclassified": 2, "service": 1, "living_street": 1,
    "tertiary": 2, "tertiary_link": 1, "secondary": 4, "secondary_link": 1,
    "primary": 4, "primary_link": 1, "trunk": 4, "trunk_link": 1,
}

PATH_TYPES = {"cycleway", "path", "footway", "pedestrian", "track", "bridleway", "steps"}
NO_BIKES = {"motorway", "motorway_link", "construction", "proposed", "raceway", "bus_guideway"}
UNPAVED = {"unpaved", "gravel", "fine_gravel", "dirt", "ground", "grass", "sand", "mud", "earth", "compacted"}

# Whether riding on a plain sidewalk (highway=footway, no bicycle tag) is allowed.
# Calgary permits sidewalk cycling (yielding to pedestrians); set False elsewhere.
SIDEWALK_RIDING_ALLOWED = True

# Service roads where drivers are parking, reversing or queueing across a
# rider's path. Plain and alley service roads stay in the normal rules.
MANOEUVRING_SERVICE = {"parking_aisle", "driveway", "drive-through"}


@dataclass
class Segment:
    routable: bool
    fwd: bool            # bikes may travel in way direction
    back: bool           # bikes may travel against way direction
    lts: int             # 1..4
    infra: str           # protected | pathway | painted_lane | shared_low | mixed | sidewalk | steps
    speed_kmh: float     # motor-traffic speed used for scoring
    unpaved: bool
    bike_speed_kmh: float  # expected riding speed on this segment
    lanes: float = 0       # motor lanes; 0 for off-street paths
    oneway: bool = False   # one-way for motor traffic


def _num(v: str | None) -> float | None:
    if not v:
        return None
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(mph)?", v)
    if not m:
        return None
    x = float(m.group(1))
    return x * 1.609 if m.group(2) else x


def _has_lane(tags: dict, kinds: tuple[str, ...]) -> bool:
    keys = ("cycleway", "cycleway:both", "cycleway:right", "cycleway:left")
    return any(tags.get(k, "") in kinds for k in keys)


# Unsignalised crossing stress, from Furth's published LTS criteria (Tables 6a, 6b).
# Rows: speed up to 40, 50, 60, above 60 km/h. Columns: up to 3, 4-5, 6+ lanes.
_CROSSING_NO_ISLAND = ((1, 2, 4), (1, 2, 4), (2, 3, 4), (3, 4, 4))
_CROSSING_ISLAND = ((1, 1, 2), (1, 2, 3), (2, 3, 4), (3, 4, 4))


def crossing_lts(speed_kmh: float, lanes: float, control: str = "unknown", refuge: bool = False) -> int:
    """Stress of crossing a road. Signals remove it; a flashing beacon lowers it one level."""
    if control == "signal":
        return 1
    row = 0 if speed_kmh <= 40 else 1 if speed_kmh <= 50 else 2 if speed_kmh <= 60 else 3
    col = 0 if lanes <= 3 else 1 if lanes <= 5 else 2
    lts = (_CROSSING_ISLAND if refuge else _CROSSING_NO_ISLAND)[row][col]
    return max(1, lts - 1) if control == "beacon" else lts


def score(tags: dict) -> Segment:
    hw = tags.get("highway", "")
    bicycle = tags.get("bicycle", "")
    surface = tags.get("surface", "")
    unpaved = surface in UNPAVED
    not_routable = Segment(False, False, False, 4, "none", 0, unpaved, 0)

    private = tags.get("access") in ("private", "no") and bicycle not in ("yes", "designated", "permissive")
    if not hw or hw in NO_BIKES or bicycle in ("no", "use_sidepath") or private:
        return not_routable
    if tags.get("area") == "yes":
        return not_routable

    # --- Off-street facilities ------------------------------------------
    if hw in PATH_TYPES:
        if hw == "steps":
            return Segment(True, True, True, 2, "steps", 0, False, 2.0)
        if bicycle == "dismount":
            # Riders must walk here: walking pace, and only used when needed.
            return Segment(True, True, True, 3, "sidewalk", 0, unpaved, 5.0)
        if hw == "footway" and bicycle not in ("yes", "designated", "permissive"):
            kind = tags.get("footway")
            if kind in ("sidewalk", "crossing") and not SIDEWALK_RIDING_ALLOWED:
                return not_routable
            # Sidewalks are slow, shared with pedestrians and crossed by driveways.
            # LTS 2, not 3: an all-ages rider still prefers one to a busy road.
            return Segment(True, True, True, 2 if kind == "sidewalk" else 1, "sidewalk", 0, unpaved, 10.0)
        if hw == "pedestrian" and bicycle not in ("yes", "designated"):
            return Segment(True, True, True, 1, "sidewalk", 0, unpaved, 8.0)
        speed = 14.0 if unpaved else 18.0
        oneway = tags.get("oneway") == "yes" and tags.get("oneway:bicycle") != "no"
        return Segment(True, True, not oneway, 1, "pathway", 0, unpaved, speed)

    if hw not in DEFAULT_SPEED:
        return not_routable  # e.g. bus_stop, platform, unknown

    # --- On-street ------------------------------------------------------
    speed = _num(tags.get("maxspeed")) or DEFAULT_SPEED[hw]
    lanes = _num(tags.get("lanes")) or DEFAULT_LANES.get(hw, 2)
    oneway = tags.get("oneway") in ("yes", "1", "true")
    contraflow = tags.get("oneway:bicycle") == "no" or _has_lane(tags, ("opposite", "opposite_lane", "opposite_track"))
    lanes_per_dir = lanes if oneway else max(1, lanes / 2)
    fwd, back = True, (not oneway) or contraflow
    if tags.get("oneway") == "-1":
        fwd, back = contraflow, True

    if hw == "trunk" and bicycle not in ("yes", "designated"):
        # Calgary's trunk roads (e.g. Crowchild/Glenmore-style) are not bike routes.
        return not_routable

    bike_speed = 18.0

    # Physically separated cycle track
    if _has_lane(tags, ("track", "separate", "opposite_track")):
        return Segment(True, fwd, back, 1, "protected", speed, unpaved, bike_speed, lanes, oneway)

    # Painted bike lane (Furth 2017 bike-lane-not-alongside-parking table, simplified)
    if _has_lane(tags, ("lane", "opposite_lane")):
        buffered = tags.get("cycleway:buffer") not in (None, "no") or tags.get("cycleway:right:buffer") not in (None, "no")
        if speed <= 40 and lanes_per_dir <= 1:
            lts = 1
        elif speed <= 50 and lanes_per_dir <= 1:
            lts = 1 if buffered else 2
        elif speed <= 50:
            lts = 2 if buffered else 3
        elif speed <= 60:
            lts = 3
        else:
            lts = 4
        return Segment(True, fwd, back, lts, "painted_lane", speed, unpaved, bike_speed, lanes, oneway)

    # Mixed traffic
    if hw == "service" and tags.get("service") in MANOEUVRING_SERVICE:
        lts = 3
    elif hw in ("living_street", "service"):
        lts = 1 if speed <= 30 else 2
    elif speed <= 40 and lanes <= 2:
        lts = 1 if hw in ("residential", "unclassified") else 2
    elif speed <= 50 and lanes <= 2 and hw in ("residential", "unclassified"):
        lts = 2
    elif speed <= 50 and lanes <= 3:
        lts = 3
    else:
        lts = 4
    if tags.get("cycleway") == "shared_lane" and lts > 1 and speed <= 40:
        lts = max(1, lts - 1)  # sharrows only help on slow streets
    infra = "shared_low" if lts <= 2 else "mixed"
    return Segment(True, fwd, back, lts, infra, speed, unpaved, bike_speed, lanes, oneway)
