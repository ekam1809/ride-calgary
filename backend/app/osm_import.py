"""Build a bike Graph from OpenStreetMap XML (.osm, e.g. Overpass output).

Streams the file with iterparse so a whole-city extract fits in memory.
Ways are split into edges at every intersection node.
"""
from __future__ import annotations

from collections import Counter
import xml.etree.ElementTree as ET

from .crossings import annotate
from .geo import haversine
from .graph import Edge, Graph
from .lts import score


def _node_control(tags: dict) -> str | None:
    """Crossing control mapped on an OSM node, or None if it isn't a crossing."""
    crossing = tags.get("crossing", "")
    if tags.get("highway") == "traffic_signals" or crossing == "traffic_signals" or tags.get("crossing:signals") == "yes":
        return "signal"
    if tags.get("highway") != "crossing" and not crossing:
        return None
    if crossing in ("marked", "uncontrolled", "zebra") or tags.get("crossing:markings") not in (None, "no"):
        return "marked"
    return "none" if crossing in ("unmarked", "no") else "unknown"


def _read(path: str):
    node_coords: dict[int, tuple[float, float]] = {}
    ways: list[tuple[int, list[int], dict]] = []
    controls: list[tuple[float, float, str]] = []
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "node":
            lat, lon = float(el.get("lat")), float(el.get("lon"))
            node_coords[int(el.get("id"))] = (lat, lon)
            control = _node_control({t.get("k"): t.get("v") for t in el.findall("tag")})
            if control:
                controls.append((lat, lon, control))
            el.clear()
        elif el.tag == "way":
            tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
            if "highway" in tags:
                refs = [int(nd.get("ref")) for nd in el.findall("nd")]
                ways.append((int(el.get("id")), refs, tags))
            el.clear()
        elif el.tag == "relation":
            el.clear()
    return node_coords, ways, controls


# Road classes where a posted speed from outside OSM can replace our default.
_POSTED_SPEED_ROADS = {"residential", "unclassified", "tertiary", "tertiary_link", "secondary",
                       "secondary_link", "primary", "primary_link"}


def build_graph(path: str, source_label: str = "", extra_controls: list | None = None, posted_speed=None) -> Graph:
    """Build the graph.

    `extra_controls` are (lat, lon, kind) from outside OSM, e.g. City signals.
    `posted_speed` maps a way's lat/lon line to a speed, used when OSM has no maxspeed.
    """
    node_coords, ways, controls = _read(path)

    scored = []
    usage: Counter[int] = Counter()
    for wid, refs, tags in ways:
        refs = [r for r in refs if r in node_coords]
        if posted_speed and "maxspeed" not in tags and tags.get("highway") in _POSTED_SPEED_ROADS and len(refs) > 1:
            kmh = posted_speed([node_coords[r] for r in refs])
            if kmh:
                tags = {**tags, "maxspeed": str(int(kmh))}
        seg = score(tags)
        if not seg.routable or len(refs) < 2:
            continue
        scored.append((wid, refs, tags, seg))
        usage.update(refs)
        usage[refs[0]] += 1  # endpoints are always split points
        usage[refs[-1]] += 1

    osm_to_idx: dict[int, int] = {}
    nodes: list[tuple[float, float]] = []

    def idx(osm_id: int) -> int:
        i = osm_to_idx.get(osm_id)
        if i is None:
            i = osm_to_idx[osm_id] = len(nodes)
            nodes.append(node_coords[osm_id])
        return i

    edges: list[Edge] = []
    for wid, refs, tags, seg in scored:
        start = 0
        for k in range(1, len(refs)):
            if usage[refs[k]] > 1 or k == len(refs) - 1:
                piece = refs[start:k + 1]
                geom = [idx(r) for r in piece]
                length = sum(haversine(*nodes[a], *nodes[b]) for a, b in zip(geom, geom[1:]))
                if length > 0:
                    edges.append(Edge(
                        id=len(edges), u=geom[0], v=geom[-1], geom=geom, length_m=round(length, 2),
                        lts=seg.lts, infra=seg.infra, highway=tags.get("highway", ""),
                        name=tags.get("name", ""), fwd=seg.fwd, back=seg.back,
                        unpaved=seg.unpaved, bike_speed_kmh=seg.bike_speed_kmh, osm_way=wid,
                        speed_kmh=seg.speed_kmh, lanes=seg.lanes, oneway=seg.oneway,
                    ))
                start = k
    meta = {"source": source_label or path, "ways": len(scored), "edges": len(edges), "nodes": len(nodes)}
    g = Graph(nodes, edges, meta, controls + (extra_controls or []))
    annotate(g)
    meta["crossings"] = len(g.crossings)
    return g
