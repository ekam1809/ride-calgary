# How streets are scored

Level of Traffic Stress, after Mekuria, Furth & Nixon (2012) and Furth (2017),
simplified to what OpenStreetMap tags support. Rules live in `backend/app/lts.py`.

| LTS | Who's comfortable | Typical Calgary examples |
|---|---|---|
| 1 | Almost everyone, incl. kids | Regional pathways, cycle tracks, 40 km/h residential streets |
| 2 | Most adults | Painted lane on a 50 km/h two-lane street; 50 km/h local street |
| 3 | Confident riders | Painted lane on multi-lane 50 km/h road; busier collectors |
| 4 | Strong & fearless | 60+ km/h arterials, multi-lane roads without bike facilities |

Decision order: not bikeable (motorway, trunk, `bicycle=no`, private) →
off-street path → separated track → painted lane (speed × lanes per direction,
buffer bonus) → mixed traffic (speed × lanes × road class).

Stricter cases for places that look calm on paper:

- Plain sidewalks (`footway=sidewalk` with no `bicycle` permission) are LTS 2, with a
  further routing penalty. They stay below LTS 3 so an all-ages route still
  prefers a sidewalk to a busy road.
- Parking aisles, driveways and drive-throughs are LTS 3.
- `bicycle=dismount` ways are LTS 3 at walking pace.

Defaults when tags are missing: residential 40 km/h (Calgary 2021 default),
collectors/arterials 50, primary 60.

City posted speeds fill in where OpenStreetMap has no `maxspeed`, except on service roads.

## Crossings

A street segment score can't see a rider crossing a major road, so crossings are
scored separately using Furth's published unsignalised crossing tables (the 2014
tables, 6a and 6b). Speed and lanes set the stress, with a lower table for a refuge.

| Control | Effect |
|---|---|
| Signal | No crossing stress |
| Flashing beacon | One level lower. Our assumption: Furth only credits beacons shown to work locally |
| Marked, unmarked or not mapped | No credit |

The same geometric detector runs on our routes and Google's. It reported a crossing
on 6 of 206 real bridges and tunnels near busy roads, so counts include some false positives.

## Validation

City bikeway comfort levels and pathway records are validation-only and never feed the
rules, which a test enforces. See `reports/lts_validation.md`. The scale fails all four
pass marks on the hold-out half. Comfort levels describe facility types, not how
riding feels, and don't cover ordinary streets.

**Not yet modelled:** traffic volume in the scale, parking-lane interaction, hills,
stops, winter maintenance. See PLAN.md.
