"""Download City of Calgary open datasets used to enrich the OSM network.

Needs network access. The portal is https://data.calgary.ca (Socrata).

Datasets with an ID were confirmed on the portal. Those marked None are still
to be found: run with --search to list candidates, then paste the 4x4 ID in.

Bikeways and the pathway sets are VALIDATION ONLY: they judge our stress scale,
so they must never feed lts.py, profiles.py or router.py.

    python scripts/fetch_calgary_open_data.py --search
    python scripts/fetch_calgary_open_data.py
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request

PORTAL = "https://data.calgary.ca"
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "open_data")

# key -> (search keywords, dataset id or None, what we use it for)
DATASETS = {
    "bikeways": ("bikeways", "jjqk-9b73", "validation only: City comfort level for on-street bikeways"),
    "pathways": ("pathways", "qndb-27qm", "validation only: City pathway network and status"),
    "pathway_connectors": ("pathway connector", "6eun-p5zf", "validation only: links between pathways"),
    "speed_limits": ("speed limits", "2bwu-t32v", "posted speeds, mostly collectors and arterials"),
    "neighbourhood_speed_limits": ("neighbourhood speed limits", "6qn4-9vc6", "posted speeds on residential streets"),
    "traffic_volumes_2022": ("traffic volumes 2022", "57me-rcwr", "daily traffic on major roads"),
    "traffic_volumes_2023": ("traffic volumes 2023", "bjag-w7zi", "daily traffic on major roads"),
    "traffic_volumes_2024": ("traffic volumes 2024", "cauu-7hnw", "daily traffic on major roads"),
    "traffic_signals": ("traffic signals", "qr97-4jvx", "signals and pedestrian beacons at crossings"),
    "snow_priority": ("snow and ice control priority", None, "winter profile: which routes/pathways get cleared first"),
    "closures": ("pathway closures", None, "temporary closures/detours to block in routing"),
}


def search(term: str) -> list[dict]:
    q = urllib.parse.urlencode({"q": term, "domains": "data.calgary.ca", "limit": 8})
    with urllib.request.urlopen(f"https://api.us.socrata.com/api/catalog/v1?{q}", timeout=30) as r:
        data = json.load(r)
    return [{"id": x["resource"]["id"], "name": x["resource"]["name"], "type": x["resource"].get("type")}
            for x in data.get("results", [])]


def download(ds_id: str, path: str):
    url = f"{PORTAL}/resource/{ds_id}.geojson?$limit=500000"
    with urllib.request.urlopen(url, timeout=300) as r, open(path, "wb") as f:
        f.write(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", action="store_true", help="list candidate dataset IDs")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    for key, (term, ds_id, why) in DATASETS.items():
        if a.search:
            print(f"\n== {key}: {why}")
            for hit in search(term):
                print(f"   {hit['id']}  {hit['name']}  ({hit['type']})")
            continue
        if not ds_id:
            print(f"skip {key}: dataset id not set yet (run --search)")
            continue
        path = os.path.join(OUT, f"{key}.geojson")
        print(f"downloading {key} ({ds_id}) -> {path}")
        download(ds_id, path)


if __name__ == "__main__":
    main()
