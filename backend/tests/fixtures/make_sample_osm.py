"""Generate a SYNTHETIC test network placed over Calgary coordinates.

This is not real Calgary data. It's a small street grid with the situations
the router must handle, so tests can run without network access:

  row 8  ===== Riverside Pathway (cycleway, LTS 1) ==================
  row 4  ----- Centre Ave (primary, 60 km/h, 4 lanes, LTS 4) --------
           ..... sidewalk running beside Centre Ave (footway) .....
  row 2  ----- Painted Lane Rd (50 km/h, painted lane, LTS 2) cols 0-6
  col 2  | Cycle Track St (cycleway=track, LTS 1)
  col 6  | Arterial Trail (primary, 60 km/h, 6 lanes, LTS 4)
  col 10 | Oneway St (northbound only, rows 4-8)
  col 12 | Freeway (motorway, not bikeable)
  plus residential (40 km/h) streets in two neighbourhoods.
"""
from __future__ import annotations

import sys
from xml.sax.saxutils import quoteattr

LAT0, LON0, DLAT, DLON = 51.040, -114.090, 0.0015, 0.0025


def nid(r: int, c: int) -> int:
    return 1000 + r * 100 + c


def build() -> str:
    nodes: dict[int, tuple[float, float]] = {}
    ways: list[tuple[int, list[int], dict]] = []

    def grid_node(r, c):
        i = nid(r, c)
        nodes[i] = (LAT0 + r * DLAT, LON0 + c * DLON)
        return i

    def way(refs, **tags):
        ways.append((len(ways) + 1, refs, {k.replace("__", ":"): str(v) for k, v in tags.items()}))

    def row(r, c0, c1, **tags):
        way([grid_node(r, c) for c in range(c0, c1 + 1)], **tags)

    def col(c, r0, r1, **tags):
        way([grid_node(r, c) for r in range(r0, r1 + 1)], **tags)

    # Major links
    row(8, 0, 11, highway="cycleway", name="Riverside Pathway (synthetic)", surface="asphalt")
    row(4, 0, 12, highway="primary", name="Centre Ave (synthetic)", maxspeed=60, lanes=4)
    row(2, 0, 6, highway="secondary", name="Painted Lane Rd (synthetic)", maxspeed=50, lanes=2, cycleway="lane")
    col(2, 0, 8, highway="secondary", name="Cycle Track St (synthetic)", maxspeed=50, lanes=2, cycleway="track")
    col(6, 0, 8, highway="primary", name="Arterial Trail (synthetic)", maxspeed=60, lanes=6)
    col(10, 4, 8, highway="residential", name="Oneway St (synthetic)", oneway="yes")
    col(12, 0, 8, highway="motorway", name="Freeway (synthetic)", maxspeed=100, lanes=6)

    # West neighbourhood residential
    row(0, 0, 6, highway="residential", name="1 St S (synthetic)")
    col(0, 0, 8, highway="residential", name="West Rd (synthetic)")
    for r in (1, 3, 5, 6, 7):
        row(r, 0, 2, highway="residential", name=f"W{r} Lane (synthetic)")
    # East neighbourhood residential
    for r in (5, 6, 7):
        row(r, 6, 11, highway="residential", name=f"E{r} Cres (synthetic)")
    col(11, 4, 8, highway="residential", name="East Rd (synthetic)")

    # Sidewalk alongside Centre Ave, ~13 m south, joined at both ends
    sw = []
    for c in range(0, 12):
        i = 5000 + c
        nodes[i] = (LAT0 + 4 * DLAT - 0.00012, LON0 + c * DLON)
        sw.append(i)
    way(sw, highway="footway", footway="sidewalk")
    way([nid(4, 0), sw[0]], highway="footway", footway="crossing")
    way([nid(4, 11), sw[-1]], highway="footway", footway="crossing")

    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="ride-calgary synthetic fixture">']
    for i, (lat, lon) in sorted(nodes.items()):
        out.append(f'  <node id="{i}" lat="{lat:.7f}" lon="{lon:.7f}"/>')
    for wid, refs, tags in ways:
        out.append(f'  <way id="{wid}">')
        out += [f'    <nd ref="{r}"/>' for r in refs]
        out += [f'    <tag k={quoteattr(k)} v={quoteattr(v)}/>' for k, v in tags.items()]
        out.append("  </way>")
    out.append("</osm>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "calgary_sample.osm"
    with open(path, "w") as f:
        f.write(build())
    print("wrote", path)
