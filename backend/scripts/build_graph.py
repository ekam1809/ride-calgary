"""Build the routing graph from an OSM XML file.

    python scripts/build_graph.py data/calgary.osm data/calgary.graph.json.gz
"""
from __future__ import annotations

import os
import sys
import time
from collections import Counter
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.city_data import posted_speed_lookup  # noqa: E402
from app.osm_import import build_graph  # noqa: E402


SIGNAL_KINDS = {
    "Traffic signal": "signal", "Traffic signal T intersection": "signal",
    "1/2 signal": "signal", "1/4 signal": "signal",
    "Pedestrian RRFB": "beacon", "Overhead Flasher": "beacon",
}


def city_signals(path: str) -> list[tuple[float, float, str]]:
    """City-maintained signals and beacons, if the open data has been downloaded."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        features = json.load(f)["features"]
    return [(p["geometry"]["coordinates"][1], p["geometry"]["coordinates"][0], SIGNAL_KINDS[p["properties"]["int_type"]])
            for p in features if p["geometry"] and p["properties"].get("int_type") in SIGNAL_KINDS]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    t = time.time()
    open_data = os.path.join(os.path.dirname(os.path.abspath(dst)), "open_data")
    signals = city_signals(os.path.join(open_data, "traffic_signals.geojson"))
    posted = posted_speed_lookup(open_data)
    print(f"city signals and beacons: {len(signals)}; posted speeds: {'yes' if posted else 'no'}")
    g = build_graph(src, os.path.basename(src), signals, posted)
    g.save(dst)
    km = Counter()
    for e in g.edges:
        km[e.lts] += e.length_m / 1000
    print(f"built {dst} in {time.time() - t:.1f}s: {g.meta}")
    for lts in sorted(km):
        print(f"  LTS {lts}: {km[lts]:8.1f} km")


if __name__ == "__main__":
    main()
