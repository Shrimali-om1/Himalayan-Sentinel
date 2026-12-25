# Himalayan Sentinel

Himalayan Sentinel is an experimental compound-hazard intelligence and geospatial risk-screening capstone for a bounded Kullu–Manali pilot. It combines a Next.js/MapLibre interface and FastAPI service for weather provenance, transparent screening, infrastructure proximity, disaster-chain hypotheses, scenarios, reports, and unverified incident submissions.

> **This is not an official warning system.** The bundled records are permanently labelled **DEMO DATA — NOT A LIVE OBSERVATION**. Screening scores are not landslide probabilities, disaster confirmations, or instructions for emergency action.

## What works now

Phase 4 adds a boundary-clipped DEM screening grid, explainable heuristic scores, union-based PostGIS exposure, evidence-labelled pathways and saved hypothetical scenarios. See the [analytical methodology](docs/ANALYTICAL_METHODOLOGY.md) for formulas, assumptions, limitations and reproduction.

- Eight-page responsive frontend with MapLibre layers, source register, interactive chain nodes, scenario calculation, report generator, and incident form.
- FastAPI endpoints with Pydantic validation, CORS, OpenAPI documentation, error handling, and a dependency-free SQLite deterministic demo fallback.
- A live, cached Open-Meteo forecast connector at `/api/weather/live`, used on the Situation Room and hazard pages. If unavailable, the UI falls back to a separately labelled demo fixture.
- A Copernicus GLO-30 download and DEM processing workflow that clips elevation, derives slope in UTM 43N, and serves map previews and provenance.
- A Geofabrik PBF importer and optional bounded Overpass workflow for roads, bridges, waterways, healthcare, schools, buildings and settlements.
- An optional PostgreSQL/PostGIS adapter selected by backend-only `DATABASE_URL`; SQLite remains the default demo database.
- Demonstration hazard cells, assets, rainfall, and chain relationships with provenance labels.
- Postgres/PostGIS-oriented schema migration for moving from the demo fallback to production-style spatial storage.

## Quick start (PowerShell)

Internet access to npm and PyPI is required once to install packages. Node.js 22+ is recommended for the current MapLibre dependency tree; Python 3.14 was used for backend verification.

```powershell
# Terminal 1
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Terminal 2
cd frontend
npm install
Copy-Item .env.local.example .env.local
npm run dev
```

Open [http://localhost:3000](http://localhost:3000), then inspect API documentation at [http://localhost:8000/docs](http://localhost:8000/docs).

The local demo database is created and seeded automatically on API startup. To seed explicitly, run `python scripts/seed_demo.py` from `backend` after dependencies are installed.

## Ingestion workflows

The [regional geospatial guide](docs/GEOSPATIAL_DATA.md) covers Copernicus GLO-30 downloads, terrain processing, Geofabrik PBF and GeoJSON imports, licensing and verification. The pilot uses an illustrative boundary. Terrain and infrastructure provenance is tracked separately from the screening assumptions.

Use the commands in [Regional geospatial data](docs/GEOSPATIAL_DATA.md) after configuring the database. The pilot validation used genuine Copernicus and Geofabrik data in an isolated PostGIS database. Downloads and derived rasters remain local.

The DEM processing command expects a valid GeoTIFF overlapping the configured pilot. The default boundary is illustrative; supply/review a study boundary before interpreting any raster summary. The Overpass workflow makes one bounded query and caches records locally; avoid frequent repeated runs and follow Overpass usage guidance. OSM feature counts describe retrieved records only.
If the default Overpass host is unavailable, set backend `OVERPASS_URL` to another global-coverage endpoint listed by the [OpenStreetMap Overpass API wiki](https://wiki.openstreetmap.org/wiki/Overpass_API). The endpoint is configurable; public instances can be overloaded.

## PostGIS path

Native PostgreSQL/PostGIS requires no Docker. Copy `backend/.env.example` to `backend/.env` and set `DATABASE_URL` to your local connection URL for `sentinel_user` and `himalayan_sentinel`. Keep the password in the ignored local file or process environment and URL-encode special characters. Enable PostGIS in the database and grant the role permission to create objects in the application schema. Startup applies pending migrations and seeds illustrative data when `DEMO_MODE=true`. See [database details](docs/DATABASE.md) and [setup](docs/SETUP.md). The SQLite URL remains available for the demo fallback. Never place database credentials in the frontend.

## Test and verify

```powershell
cd backend
pytest -q

cd ..\frontend
npm run typecheck
npm run lint
npm run test
npm run test:contracts
npm run build
```

The backend suite does not call external weather or map services. Set `POSTGIS_TEST_DATABASE_URL` to a test database connection for the five real PostGIS integration tests. They create and remove isolated schemas. Without it, those tests are skipped. Frontend `npm run test` runs component tests, while `npm run test:contracts` checks source-level UI and API contracts. See [docs/SETUP.md](docs/SETUP.md) for environment details, [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for provenance, and [docs/DEMONSTRATION_GUIDE.md](docs/DEMONSTRATION_GUIDE.md) for the presentation flow.

## Structure

```text
frontend/                 Next.js App Router interface
backend/app/              FastAPI API, models, services, demo fixtures
backend/tests/            deterministic endpoint tests
backend/migrations/       PostGIS-oriented schema migration
data/                     local raw, processed, raster locations (ignored)
docs/                     setup, architecture, methodology, limitations, guide
```

## Environment variables

Copy `.env.example` / `backend/.env.example`. `DATABASE_URL`, `ALLOWED_ORIGINS`, and `DEMO_MODE` are supported. No API key is currently required for Open-Meteo. Do not put database credentials in the frontend.

