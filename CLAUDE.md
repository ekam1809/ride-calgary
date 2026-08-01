# Ride Calgary: notes for Claude Code

Low-stress bike routing for Calgary, compared against Google Maps bike directions.

## Layout
- `backend/app/` routing core (stdlib-only Python): `lts.py` stress rules, `osm_import.py`,
  `graph.py`, `router.py` (A*), `profiles.py`, `metrics.py`, `google_routes.py`, `matching.py`,
  `service.py` (handlers), `api.py` (FastAPI), `devserver.py` (stdlib server, same API)
- `backend/scripts/` fetch OSM, build graph, benchmark
- `frontend/` Vite + React + MapLibre
- `docs/PLAN.md` roadmap, `docs/LTS.md` scoring method

## Commands
- Everything: `bash run_mac.sh` (downloads data on first run, serves http://127.0.0.1:8000)
- Tests: `cd backend && python3 -m pytest -q` (offline, synthetic fixture)
- Frontend hot reload: `cd frontend && npm run dev` (proxies /api to :8000)

## Rules
- Keep the routing core dependency-free (stdlib only).
- Never store Google route geometry; it's scored on the fly (Google terms).
- Comparisons without a key must stay labelled MOCK.
- Add or update a test with every change to `lts.py`, `router.py` or `metrics.py`.
