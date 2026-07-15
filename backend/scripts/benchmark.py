"""Benchmark our routes against Google's bike directions across Calgary.

    python scripts/benchmark.py --profile comfortable --out reports/
    python scripts/benchmark.py --limit 10          # quick check
    python scripts/benchmark.py --long              # 15-40 km cross-city trips, reported separately

Without GOOGLE_MAPS_API_KEY the "external" side is the MOCK stress-blind
router, and the report says so in its title.

Only aggregate *scores* are written; Google route geometry is never saved.
Review the Google Maps Platform terms before publishing results.
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import itertools
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import service  # noqa: E402
from app.profiles import PROFILES  # noqa: E402
from app.geo import haversine  # noqa: E402

# Approximate coordinates of common Calgary trip ends (verify on a map
# before publishing; they only need to be within ~100 m of a street).
PLACES = {
    "City Hall": (51.0453, -114.0573),
    "University of Calgary": (51.0780, -114.1300),
    "SAIT": (51.0645, -114.0890),
    "Mount Royal University": (51.0115, -114.1330),
    "Chinook Centre": (50.9985, -114.0730),
    "Kensington": (51.0525, -114.0870),
    "Inglewood": (51.0380, -114.0230),
    "Marda Loop": (51.0220, -114.1030),
    "Bowness Park": (51.0960, -114.2190),
    "Fish Creek (Bow Valley Ranch)": (50.9230, -114.0100),
    "Calgary Zoo (north entrance)": (51.0473, -114.0260),
    "Foothills Medical Centre": (51.0650, -114.1340),
    "Stampede Park": (51.0375, -114.0520),
    "Edworthy Park": (51.0593, -114.1606),
    "Prince's Island Park": (51.0550, -114.0700),
    "Bridgeland": (51.0530, -114.0400),
    "Mission (4 St SW)": (51.0330, -114.0710),
    "Southcentre": (50.9480, -114.0640),
    "Crowfoot": (51.1230, -114.2070),
    "Market Mall": (51.0850, -114.1560),
}

# Outer trip ends, used only with --long so the standard trip set stays comparable.
LONG_PLACES = {
    "Morley Trail": (51.0812, -114.1192),
    "Chestermere": (51.0531, -113.8246),
    "Seton": (50.8825, -113.9490),
    "Tuscany": (51.1345, -114.2360),
    "Saddletowne": (51.1250, -113.9480),
    "Shawnessy": (50.9140, -114.0690),
    "West Hills": (51.0425, -114.2075),
}

COLS = ["origin", "destination", "straight_km", "provider",
        "ours_km", "ours_min", "ours_low_pct", "ours_lts1_pct", "ours_lts4_m", "ours_gaps",
        "ext_km", "ext_min", "ext_low_pct", "ext_lts1_pct", "ext_lts4_m", "ext_gaps", "ext_unmatched_pct",
        "ext_options", "default_km", "default_min", "default_low_pct", "default_lts4_m",
        "ours_city_pct", "ext_city_pct", "ours_with_paths_pct", "ext_with_paths_pct", "default_city_pct", "ours_busy_m", "ext_busy_m",
        "ours_not_rated_pct", "ext_not_rated_pct",
        "ours_crossings", "ext_crossings", "default_crossings", "ours_crossings_lts4", "ext_crossings_lts4", "error"]


def lts1_pct(summary: dict) -> float:
    """Share of matched distance on LTS 1 only, stricter than low_stress_pct."""
    matched = sum(summary["by_lts_m"].values())
    return round(100 * summary["by_lts_m"]["1"] / matched, 1) if matched else 0.0


def assessment_columns(side: str, a: dict) -> dict:
    """CSV columns for a route's independent score and crossing counts."""
    rated = a["independent"]
    return {f"{side}_city_pct": rated["comfortable_pct"] if rated else None,
            f"{side}_with_paths_pct": rated["comfortable_with_paths_pct"] if rated else None,
            f"{side}_busy_m": rated["busy_m"] if rated else None,
            f"{side}_not_rated_pct": rated["not_rated_pct"] if rated else None,
            f"{side}_crossings": a["crossings"]["busy_unsignalled"],
            f"{side}_crossings_lts4": a["crossings"]["lts4"]}


def pairs(min_km: float, max_km: float, places: dict = PLACES):
    for (a, pa), (b, pb) in itertools.combinations(places.items(), 2):
        d = haversine(*pa, *pb) / 1000
        if min_km <= d <= max_km:
            yield a, pa, b, pb, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="comfortable")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-km", type=float)
    ap.add_argument("--max-km", type=float)
    ap.add_argument("--long", action="store_true", help="cross-city trips, written to separate *_long files")
    ap.add_argument("--no-crossing-cost", action="store_true", help="route as if crossings carried no cost, for before/after runs")
    ap.add_argument("--sleep", type=float, default=0.2, help="pause between Google calls")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    if a.no_crossing_cost:
        PROFILES[a.profile] = dataclasses.replace(PROFILES[a.profile], crossing_cost={})

    min_km = a.min_km if a.min_km is not None else (15 if a.long else 1.5)
    max_km = a.max_km if a.max_km is not None else (40 if a.long else 15)
    places = {**PLACES, **LONG_PLACES} if a.long else PLACES
    stem = f"benchmark_{a.profile}{'_long' if a.long else ''}"

    rows = []
    todo = list(pairs(min_km, max_km, places))
    if a.limit:
        todo = todo[:a.limit]
    for i, (na, pa, nb, pb, d) in enumerate(todo, 1):
        row = {"origin": na, "destination": nb, "straight_km": round(d, 2), "error": ""}
        try:
            r = service.compare(f"{pa[0]},{pa[1]}", f"{pb[0]},{pb[1]}", a.profile)
            o, x = r["ours"]["summary"], r["external"]["summary"]
            default = next(opt for opt in r["external"]["options"] if opt["is_default"])
            row.update(provider=r["external"]["provider"],
                       ours_km=round(o["distance_m"] / 1000, 2), ours_min=round(o["duration_s"] / 60, 1),
                       ours_low_pct=o["low_stress_pct"], ours_lts1_pct=lts1_pct(o),
                       ours_lts4_m=o["lts4_m"], ours_gaps=o["network_gaps"],
                       ext_km=round(x["distance_m"] / 1000, 2), ext_min=round(x["duration_s"] / 60, 1),
                       ext_low_pct=x["low_stress_pct"], ext_lts1_pct=lts1_pct(x),
                       ext_lts4_m=x["lts4_m"], ext_gaps=x["network_gaps"],
                       ext_unmatched_pct=x["unmatched_pct"], ext_options=len(r["external"]["options"]),
                       default_km=round(default["distance_m"] / 1000, 2), default_min=round(default["duration_s"] / 60, 1),
                       default_low_pct=default["low_stress_pct"], default_lts4_m=default["lts4_m"],
                       default_city_pct=default["comfortable_pct"], default_crossings=default["busy_crossings"],
                       **assessment_columns("ours", r["ours"]["assessment"]),
                       **assessment_columns("ext", r["external"]["assessment"]))
        except Exception as e:  # keep going; record the failure
            row["error"] = str(e)[:200]
        rows.append(row)
        print(f"[{i}/{len(todo)}] {na} -> {nb}: {row.get('ours_low_pct')}% vs {row.get('ext_low_pct')}% low-stress {row['error']}")
        if row.get("provider") == "google":
            time.sleep(a.sleep)

    csv_path = os.path.join(a.out, f"{stem}.csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)

    md_path = os.path.join(a.out, f"{stem}.md")
    with open(md_path, "w") as f:
        f.write(report(rows, a.profile))
    print(f"\nwrote {csv_path}\nwrote {md_path}")


def report(rows: list[dict], profile: str) -> str:
    ok = [r for r in rows if not r["error"] and r.get("ext_low_pct") is not None]
    providers = {r["provider"] for r in ok}
    label = "Google Maps" if providers == {"google"} else "MOCK stress-blind router (no Google key)"
    if not ok:
        return f"# Benchmark ({profile})\n\nNo successful trips.\n"

    def med(k):
        return round(statistics.median(float(r[k]) for r in ok), 1)

    def row_pair(title, ours, theirs, unit=""):
        return f"| {title} | {med(ours)}{unit} | {med(theirs)}{unit} |"

    name = label.split(" (")[0]
    has_city = all(r.get("ours_city_pct") not in (None, "") for r in ok)
    has_crossings = all(r.get("ours_crossings") not in (None, "") for r in ok)

    detour = statistics.median(r["ours_km"] / r["ext_km"] for r in ok if r["ext_km"])
    worse = sum(1 for r in ok if r["ext_lts4_m"] > 500)
    lines = [
        f"# Ride Calgary vs {label}",
        f"Profile: **{profile}** · trips: **{len(ok)}** (failed: {len(rows) - len(ok)})",
        "",
        "## Independent of the scale this router optimises",
        "",
        "Comfort and busy-road figures come from City of Calgary data. The second comfort row also credits paved "
        "off-street paths in OpenStreetMap that the City has no record of, for both routes. Crossings use one detector for both routes.",
        "",
        "| Median per trip | Ride Calgary | " + name + " |",
        "|---|---|---|",
        *([row_pair("Comfortable share (City data only)", "ours_city_pct", "ext_city_pct", "%"),
           row_pair("Comfortable share (City data plus paved paths the City lacks)", "ours_with_paths_pct", "ext_with_paths_pct", "%"),
           row_pair("Metres on busy roads (City data)", "ours_busy_m", "ext_busy_m"),
           row_pair("Not rated by the City", "ours_not_rated_pct", "ext_not_rated_pct", "%")] if has_city else []),
        *([row_pair("Unsignalled busy-road crossings", "ours_crossings", "ext_crossings")] if has_crossings else []),
        f"| Distance (km) | {med('ours_km')} | {med('ext_km')} |",
        "",
        "## On the scale this router optimises",
        "",
        "Ride Calgary is built to do well here, so this is not independent evidence.",
        "",
        "| Median per trip | Ride Calgary | " + name + " |",
        "|---|---|---|",
        f"| Low-stress share (LTS 1–2) | {med('ours_low_pct')}% | {med('ext_low_pct')}% |",
        f"| Calmest share (LTS 1 only) | {med('ours_lts1_pct')}% | {med('ext_lts1_pct')}% |",
        f"| Metres on LTS 4 roads | {med('ours_lts4_m')} | {med('ext_lts4_m')} |",
        f"| Network gaps hit | {med('ours_gaps')} | {med('ext_gaps')} |",
        "",
        f"- The external column is the least stressful of each trip's route options (median {med('ext_options'):.0f} options).",
        *([f"- Trips crossing at least one LTS 4 road without a signal: Ride Calgary "
           f"{sum(float(r['ours_crossings_lts4']) > 0 for r in ok)}/{len(ok)}, {name} "
           f"{sum(float(r['ext_crossings_lts4']) > 0 for r in ok)}/{len(ok)}."] if has_crossings else []),
        "- Times are left out: ours assume flat riding with no stops, and Google's include both.",
        f"- The external default route, for reference: median {med('default_km')} km, "
        f"{med('default_low_pct')}% low-stress, {med('default_lts4_m')} m on LTS 4.",
        f"- Our routes are a median **{(detour - 1) * 100:.0f}%** longer.",
        f"- **{worse}/{len(ok)}** external routes put riders on >500 m of LTS 4 road.",
        f"- Median unmatched share of external routes: {med('ext_unmatched_pct')}% "
        "(parts of their route our map doesn't know: check these by hand).",
    ]
    worst = sorted(ok, key=lambda r: -r["ext_lts4_m"])[:10]
    lines += ["", "## Trips where the external route is most stressful", "",
              "| Trip | Their LTS 4 m | Our LTS 4 m | Their low-stress % | Ours |", "|---|---|---|---|---|"]
    lines += [f"| {r['origin']} → {r['destination']} | {r['ext_lts4_m']} | {r['ours_lts4_m']} | "
              f"{r['ext_low_pct']}% | {r['ours_low_pct']}% |" for r in worst]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
