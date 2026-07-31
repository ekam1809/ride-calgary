# Plan and next steps

## Done offline (session 1)
- Routing core, LTS scoring, 4 profiles, metrics, Google client, map matching
- FastAPI + stdlib API, React/MapLibre UI, benchmark script, Docker
- 42 tests on a synthetic network laid over Calgary coordinates
- Perf check: 200k-node / 400k-edge grid → ~1.8 s load, <0.7 s per route, ~420 MB RAM

## Session 2: needs network access + Google key (~3–4 h)
1. `pip install`, `npm install`; run FastAPI app and Vite build for real (fix anything the stubs hid).
2. `fetch_osm.sh` → `build_graph.py` on real Calgary data. Print km per LTS level; sanity-check.
3. Spot-check LTS on streets you know: 7 St SW and 12 Ave SW cycle tracks (expect LTS 1),
   Bow River pathway (1), Macleod Trail / 16 Ave N (4), a quiet residential street (1).
   Tune `app/lts.py` where it's wrong.
4. Live Google check: compare 5 trips by hand against maps.google.com.
5. Run `benchmark.py` → first real report.

## Session 3: Calgary-specific accuracy (~3–4 h)
- `fetch_calgary_open_data.py --search` → confirm dataset IDs; join Bikeways/Pathways
  to OSM edges (nearest-line within 10 m) to fill missing tags.
- Snow & ice control priority → real `winter` profile.
- Pathway closures → blocked edges, refreshed daily.
- Traffic volumes → Furth volume thresholds for mixed-traffic LTS.
- Elevation (Canadian DEM / SRTM) → climb cost; Calgary's river valleys matter.

## Session 4: polish + deploy (~2–3 h)
- Address search (Nominatim or Photon), shareable route URLs, GPX export.
- Production tiles (MapTiler/Stadia/Protomaps); OSM tile servers aren't for app traffic.
- Deploy container (Fly.io / Render / small VM); graph file baked in or on a volume.
- Weekly cron: refetch OSM + rebuild graph.

## Known limitations
- The stress scale fails validation against City data: 48% of City Major Street km
  scores as low-stress on the hold-out half. Fixing this is the top priority.
- Crossing control is unknown at many sites, and the detector has about a 3% false-positive
  rate on bridges and tunnels. The Street View check in `reports/crossing_check.md` is open.
- Route times are flat-riding estimates, so they're not compared with Google.
- Google matching is nearest-edge with stickiness, not HMM; check `unmatched_pct`.
- Sidewalk riding is allowed (Calgary bylaw) but penalised; flag in `lts.py` if that changes.
- Benchmark place coordinates are approximate.
- Service roads and alleys have no independent rating.
