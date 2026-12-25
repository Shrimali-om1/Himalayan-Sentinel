# Setup

## Native local integration

The application reads `backend/.env` for both scripts and Uvicorn. A process-level
`DATABASE_URL` overrides the file. The local native connection requires the
password for `sentinel_user`. The current session could not authenticate on
port 5432, so native migrations and imports remain pending.

From the project root, enter the password privately and reuse the downloaded files.

```powershell
Set-Location D:\\Downloads\\browser\\Project\\himalayan-sentinel
Set-Location backend
.\\scripts\\configure_postgres.ps1
python scripts/check_local_integration.py --native
python scripts/integrate_local_data.py
python scripts/check_local_integration.py --native
python -m uvicorn app.main:app --reload --port 8000
```

The first check may report an empty study-area configuration before migrations.
If `DATABASE_URL` is set in the terminal, remove that override with
`Remove-Item Env:DATABASE_URL` before running these commands.
The integration script verifies the database identity and applies migrations,
then processes the local DEM and imports the local OSM extract as needed.
It leaves existing records in place. The password is URL-encoded and stored in
the ignored local file. If that file already contains a different connection,
edit it locally to preserve your settings.

In a separate terminal from the project root

```powershell
Set-Location frontend
npm run dev
```

In a third terminal, run `Invoke-RestMethod http://localhost:8000/api/health`.

Check for `database.driver=postgresql`, `database.username=sentinel_user` and
a PostGIS version. Open http://localhost:3000 and check Situation Room,
Hazard Analysis, Impact Analysis, Disaster Chain, Scenario Studio and Data
Sources. Enable elevation, slope, roads, bridges, rivers and essential services.
Verify the source timestamps and feature counts, then check the browser console
after navigation and refresh. A missing or changed boundary requires reprocessing.

Follow [Regional geospatial data](GEOSPATIAL_DATA.md) to download and process Copernicus terrain and import the Geofabrik extract. Configure `DATABASE_URL` in `backend/.env` before ingestion to persist data in PostGIS.

## Environment observed during development

- Windows / PowerShell workspace
- Node.js 20.20.1 and npm 10.8.2
- Python 3.14.3
- Git, Docker CLI, and PostgreSQL 18 client installed

PostGIS integration was verified using an isolated native PostgreSQL 18 cluster with PostGIS 3.7 and a non-superuser role. The existing service on port 5432 required a password, and no application credentials were present in the local environment. The existing database was left untouched.
MapLibre's current style-spec dependency declares Node 22 or newer. Use Node 22+ for a clean install without engine warnings. Browser verification of this geospatial integration remains pending.

## Local demo

### Browser hydration and map checks

The root layout renders the same `html` and `body` elements on the server and client. The application does not set `data-qb-installed`. If React reports that attribute, inspect the original HTML and compare with the live DOM in a fresh browser profile with extensions disabled. Reload the Situation Room, navigate repeatedly through Hazard Analysis and Impact Analysis, and check the console. Private mode can still allow extensions if explicitly enabled. If the mismatch persists in a clean profile, capture the full hydration diff and browser version for investigation.

For map checks, toggle terrain and infrastructure layers, zoom and pan, then refresh the page and edit a frontend component during development to exercise Fast Refresh. Check the console for resource errors and unhandled rejections. The public basemap requires network access.

1. Install Node and Python packages according to the root README.
2. Start FastAPI at port 8000. SQLite creates `data/himalayan_sentinel.db` and seeds the illustrative study area.
3. Start Next.js at port 3000.
4. Navigate through all sections. The Situation Room requests provider weather on demand and clearly labels the separate demo data when a live request fails.

## Database

For native PostgreSQL, copy `backend/.env.example` to `backend/.env` and replace its `DATABASE_URL` with the connection URL for `sentinel_user` and `himalayan_sentinel`. Enter the password only in the ignored local file or a process environment variable. URL-encode special characters in the password. The process environment takes precedence over the local file. PostGIS must already be enabled, and the role needs permission to create objects in the application schema. Start FastAPI normally. Startup applies pending migrations and seeds illustrative data when `DEMO_MODE=true`. Run `python scripts/seed_demo.py` from `backend` to repeat the seed safely. No Docker service is needed.

To run the real integration tests, set `POSTGIS_TEST_DATABASE_URL` in the shell to a test database with PostGIS and a non-superuser role permitted to create schemas. Run `python -m pytest -q` from `backend`. The tests create and remove their own uniquely named schemas. Remove the environment variable afterward to return to the default test run, which skips those tests.

## DEM prerequisites

Use a reviewed licensed GeoTIFF in metres. Run `python scripts/process_dem.py path\to\dem.tif --source "Dataset/provider" --confirm-metres` from `backend`. Include `--manifest path\to\manifest.json` to retain provenance. The processor clips to the boundary, reprojects to UTM 43N, derives slope, writes previews and stores summaries. The default boundary and screening locations are illustrative.

## OpenStreetMap

Use the [regional guide](GEOSPATIAL_DATA.md) to download and import a Geofabrik PBF. This path succeeded for the pilot. The optional `python scripts/ingest_osm.py` uses bounded sequential Overpass requests with limited retries. Set `OVERPASS_URL` in the process environment to select another global-coverage instance. Earlier Overpass requests returned 502 or timed out. Public servers are shared, so avoid frequent or parallel runs.

