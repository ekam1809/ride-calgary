# Ride Calgary

Low-stress bike and active-mobility routing for Calgary, with a built-in
comparison against Google Maps bike directions.

Every street and path is given a **Level of Traffic Stress (LTS 1–4)** score.
Routes are planned to stay on calm streets, pathways and protected lanes.
Routes are then compared with Google's on City of Calgary data the router never
sees, because a scale the router minimises can't fairly judge its own result.

## Status

| Part | State |
|---|---|
| LTS scoring from OSM tags (Calgary defaults) | built, unit-tested |
| OSM → routing graph importer | built, tested on synthetic fixture |
| A* router, 4 profiles, mid-street start/end | built, tested; <1 s/route on a city-sized graph |
| Route metrics (low-stress %, LTS 4 m, gaps) |built, tested |
| Google Routes API client + map matching |  tested against live Google, every route option scored |
| Mock comparison (no key) | works, always labelled MOCK |
| API: FastAPI + zero-dependency dev server |  dev server tested end-to-end; FastAPI app not yet run |
| React + MapLibre frontend | rendered and tested headless with a stub map; **not yet run with real map tiles** |
| Real Calgary data |  `scripts/fetch_osm.sh` |
| City of Calgary open data | `scripts/fetch_calgary_open_data.py`, then rebuild the graph |
| Crossing stress at intersections | scored for both routes and used in routing |
| Benchmark, 150 standard and 102 long trips |  run against live Google |
| Stress scale validation |  run; fails all four pass marks (see below) |

## Quick start (once network access is available)

```bash
# 1. Backend deps (core + dev server need none)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                                   # 42 tests, all offline

# 2. Real Calgary network
bash scripts/fetch_osm.sh                   # → data/calgary.osm
python scripts/build_graph.py data/calgary.osm data/calgary.graph.json.gz

# 3. Run the API
export GOOGLE_MAPS_API_KEY=...              # optional; without it you get MOCK comparisons
uvicorn app.api:app --reload --port 8000    # or: python -m app.devserver

# 4. Frontend (new terminal)
cd ../frontend && npm install && npm run dev   # http://localhost:5173

# 5. Benchmark vs Google
cd ../backend && python scripts/benchmark.py --profile comfortable --out reports/
```

Docker (single container serving API + UI):
```bash
docker build -t ride-calgary . && docker run -p 8000:8000 \
  -v $PWD/backend/data:/srv/backend/data -e GOOGLE_MAPS_API_KEY=... ride-calgary
```

## API

| Endpoint | |
|---|---|
| `GET /api/health` | graph stats, profiles, whether Google is configured |
| `GET /api/route?from=lat,lon&to=lat,lon&profile=comfortable` | our route + metrics + GeoJSON segments coloured by LTS |
| `GET /api/compare?from=…&to=…&profile=…` | ours vs Google (or mock), with a `diff` block |
| `GET /api/network?bbox=minLon,minLat,maxLon,maxLat` | stress map of streets in view |

Profiles: `comfortable` (all ages), `balanced`, `fastest`, `winter` (placeholder until snow-clearing data is joined).

## Layout

```
backend/
  app/lts.py            LTS rules (edit here to tune scoring)
  app/osm_import.py     OSM XML → graph
  app/graph.py          graph, spatial index, snapping
  app/router.py         A* with virtual start/end nodes
  app/profiles.py       comfort/time trade-offs
  app/metrics.py        route scoring (shared by ours & Google's)
  app/google_routes.py  Routes API (BICYCLE) client
  app/matching.py       snap Google's line onto our scored network
  app/service.py        request handlers (framework-free)
  app/api.py            FastAPI app      app/devserver.py  stdlib server
  scripts/              fetch data, build graph, benchmark
  tests/                pytest; synthetic Calgary-located fixture
frontend/               Vite + React + MapLibre
docs/                   PLAN.md, LTS.md
```

## What the benchmark shows

Ride Calgary against the most comfortable of Google's options, median per trip:

| | Standard trips: ours | Google | Long trips: ours | Google |
|---|---|---|---|---|
| Comfortable, City data only | 72.9% | 76.6% | 78.5% | 81.0% |
| Comfortable, plus paved paths the City lacks | 74.8% | 80.1% | 83.3% | 85.7% |
| Metres on busy roads (City data) | 363 | 379 | 1,326 | 924 |
| Distance | 9.0 km | 10.0 km | 28.2 km | 31.1 km |

Trips with an unsignalled crossing of an LTS 4 road: 0 of 150 and 0 of 102 for us,
2 and 5 for Google.

- Google isn't optimising for comfort, and its best option is chosen here using
  the same comfort score, which favours Google.
- The near-100% low-stress figure is on the scale this router minimises. It is not
  independent evidence, and that scale failed validation
  (`reports/lts_validation.md`): 48% of City Major Street km scored as low-stress.
- Times are left out, because ours assume flat riding with no stops.
- Distance is provisional until shorter routes are checked by hand. About 13% of
  route distance is alleys and service roads, which the City doesn't rate.

## Google terms

Google route geometry is scored on the fly and never saved. It's only drawn
on our map with `SHOW_GOOGLE_GEOMETRY=1`. Read the current Google Maps
Platform terms before turning that on or publishing benchmark results.
