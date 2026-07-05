"""Check our stress scale against City of Calgary data it was not built from.

    python scripts/validate_lts.py --half north    # tuning half
    python scripts/validate_lts.py --half south    # hold-out: look only once rules are frozen

Pass marks were fixed before any results were seen. Only the hold-out half
counts. City comfort levels are never used to tune the rules.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.city_data import BUSY_SPEED_KMH, BUSY_VOLUME, CityData, DEFAULT_DIR  # noqa: E402
from app.geo import resample  # noqa: E402
from app.graph import Graph  # noqa: E402

SPLIT_LAT = 51.045       # approximates the City's north and south quadrants
SAMPLE_M = 25.0
LEVELS = {1: "1 Protected", 2: "2 Community/Residential", 3: "3 Painted", 4: "4 Major Street"}


def collect(g: Graph, city: CityData, half: str) -> dict:
    conf: Counter = Counter()
    speed_ok = speed_all = pathway_ok = pathway_all = 0.0
    fast_low: Counter = Counter()
    volume_low: Counter = Counter()
    wrong_major: Counter = Counter()
    wrong_speed: Counter = Counter()
    for e in g.edges:
        coords = [g.nodes[i] for i in e.geom]
        samples = resample(coords, SAMPLE_M)
        pts = [city.proj.xy(lat, lon) for lat, lon, _ in samples]
        road = e.speed_kmh > 0
        for i, (lat, _, w) in enumerate(samples):
            if (lat >= SPLIT_LAT) != (half == "north"):
                continue
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
            heading = math.atan2(b[1] - a[1], b[0] - a[0]) if a != b else None
            km = w / 1000
            label = e.name or e.highway

            bike = city.bikeways.nearest(*pts[i], heading)
            if bike:
                level = bike[1]["level"]
                if road or (level == 1 and e.highway in ("cycleway", "path")):
                    conf[(level, e.lts)] += km
                    if level == 4 and e.lts <= 2:
                        wrong_major[label] += km
            if road:
                speed = city.speed.nearest(*pts[i], heading)
                if speed:
                    posted = speed[1]["speed"]
                    speed_all += km
                    if abs(posted - e.speed_kmh) <= 10:
                        speed_ok += km
                    else:
                        wrong_speed[f"{label} (posted {posted:.0f}, assumed {e.speed_kmh:.0f})"] += km
                    if posted >= BUSY_SPEED_KMH and e.lts <= 2 and e.infra != "protected":
                        fast_low[f"{label} [{e.highway}, posted {posted:.0f}]"] += km
                volume = city.volume.nearest(*pts[i], heading)
                if volume and volume[1]["volume"] >= BUSY_VOLUME and e.lts <= 2 and e.infra != "protected":
                    volume_low[f"{label} [{e.highway}, {volume[1]['volume']:.0f}/day]"] += km
            elif e.infra == "pathway":
                pathway_all += km
                if city.pathways.nearest(*pts[i], heading):
                    pathway_ok += km
    return {"conf": conf, "speed_ok": speed_ok, "speed_all": speed_all, "pathway_ok": pathway_ok, "pathway_all": pathway_all,
            "fast_low": fast_low, "volume_low": volume_low, "wrong_major": wrong_major, "wrong_speed": wrong_speed}


def report(r: dict, half: str) -> str:
    conf = r["conf"]
    level_km = defaultdict(float)
    for (level, _), km in conf.items():
        level_km[level] += km
    protected = 100 * conf[(1, 1)] / level_km[1] if level_km[1] else 0.0
    major_low = sum(conf[(4, l)] for l in (1, 2))
    major = 100 * major_low / level_km[4] if level_km[4] else 0.0
    speed = 100 * r["speed_ok"] / r["speed_all"] if r["speed_all"] else 0.0
    fast = sum(r["fast_low"].values())
    mark = lambda ok: "PASS" if ok else "FAIL"

    lines = [
        f"# Stress scale vs City of Calgary data ({half} half)",
        "",
        "City comfort levels describe facility types on the designated bikeway network. "
        "They test whether our labels are consistent with the City's, not how riding feels, "
        "and they don't rate ordinary streets.",
        "",
        "## Pass marks (set before seeing results)",
        "",
        "| Test | Result | Mark | |",
        "|---|---|---|---|",
        f"| City Protected km scored LTS 1 | {protected:.1f}% | at least 90% | {mark(protected >= 90)} |",
        f"| City Major Street km scored LTS 1-2 | {major:.1f}% | at most 10% | {mark(major <= 10)} |",
        f"| Assumed speed within 10 km/h of posted | {speed:.1f}% | at least 95% | {mark(speed >= 95)} |",
        f"| Roads posted 60+ scored LTS 1-2, no separated facility | {fast:.1f} km | 0 km | {mark(fast == 0)} |",
        "",
        "## Our LTS by City comfort level (km)",
        "",
        "| City level | LTS 1 | LTS 2 | LTS 3 | LTS 4 |",
        "|---|---|---|---|---|",
    ]
    for level, name in LEVELS.items():
        lines.append(f"| {name} | " + " | ".join(f"{conf[(level, l)]:.1f}" for l in (1, 2, 3, 4)) + " |")
    pct = 100 * r["pathway_ok"] / r["pathway_all"] if r["pathway_all"] else 0.0
    lines += [
        "",
        f"Our off-street paths with an active City pathway alongside: {pct:.1f}% of {r['pathway_all']:.0f} km.",
        f"Roads over {BUSY_VOLUME:,} vehicles a day scored LTS 1-2: {sum(r['volume_low'].values()):.1f} km.",
    ]
    for title, key in (("City Major Street scored LTS 1-2", "wrong_major"), ("Posted 60+ scored LTS 1-2", "fast_low"),
                       ("High volume scored LTS 1-2", "volume_low"), ("Assumed speed off by more than 10 km/h", "wrong_speed")):
        lines += ["", f"## Largest disagreements: {title}", ""]
        lines += [f"- {name}: {km:.1f} km" for name, km in r[key].most_common(10)] or ["- None"]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--half", choices=("north", "south"), required=True)
    ap.add_argument("--graph", default=os.path.join(os.path.dirname(__file__), "..", "data", "calgary.graph.json.gz"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "reports"))
    a = ap.parse_args()
    city = CityData.from_folder(DEFAULT_DIR)
    if city is None:
        sys.exit("City data missing. Run scripts/fetch_calgary_open_data.py first.")
    text = report(collect(Graph.load(a.graph), city, a.half), a.half)
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"lts_validation_{a.half}.md")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("wrote", path)


if __name__ == "__main__":
    main()
