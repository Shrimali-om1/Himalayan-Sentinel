# Regional geospatial data

## Study area

The default Kullu–Manali boundary is an illustrative rectangle in EPSG:4326. Its bounds are 77.080–77.265° E and 32.205–32.305° N. Review or configure a boundary in Settings before importing. Reprocess terrain and infrastructure whenever the boundary changes.

## Copernicus terrain

The [Copernicus DEM registry](https://registry.opendata.aws/copernicus-dem/) provides anonymous access to GLO-30 Public. Review the [Copernicus product terms](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM). Credit the European Union and ESA and retain the source attribution and license. The product is a surface model, with nominal 30 m spacing and varying vertical accuracy. Buildings and vegetation can affect slope.

From `backend`, install requirements and run

```powershell
python scripts/download_copernicus.py
python scripts/process_dem.py ..\data\raw\copernicus-glo30\Copernicus_DSM_COG_10_N32_00_E077_00_DEM.tif --source 'Copernicus DEM GLO-30 Public' --manifest ..\data\raw\copernicus-glo30\manifest.json --confirm-metres
```

For other boundaries, the downloader selects tiles automatically. The processor currently accepts one tile per run. Mosaic tiles in a GIS before processing if the area crosses a tile boundary. The manifest records URLs, download time and SHA-256. Processing clips to the polygon, reprojects to UTM 43N, masks NoData and calculates gradient-based slope in degrees. Elevation and slope GeoTIFFs and map previews are stored in `data/processed`. Per-cell summaries use 250 m circles around illustrative screening points. The rainfall input is a shared Open-Meteo forecast/model product and the screening weights and thresholds are uncalibrated.

## OpenStreetMap

The [Geofabrik Northern Zone download](https://download.geofabrik.de/asia/india/northern-zone/) contains OpenStreetMap data under [ODbL 1.0](https://www.openstreetmap.org/copyright). Credit © OpenStreetMap contributors. Coverage varies and absence of a feature does not establish absence on the ground.

```powershell
python scripts/download_osm_extract.py
python scripts/import_osm.py ..\data\raw\northern-zone-latest.osm.pbf --manifest ..\data\raw\northern-zone-latest.osm.json
```

The importer uses GDAL's OSM driver through Pyogrio to read spatially filtered layers and clips features to the selected polygon. It preserves OSM IDs and tags. Each layer may scan the regional extract, so allow several minutes. Alternatively supply a WGS84 GeoJSON FeatureCollection with original `node/123`, `way/123` or `relation/123` feature IDs and tag properties, plus a JSON manifest with `source_url` and `downloaded_at`. Use a genuine, licensed extract. Reimporting upserts IDs and marks previous snapshot records inactive without deleting them. The optional Overpass script uses sequential bounded requests and limited retries.

Set `DATABASE_URL` in the private `backend/.env` to use PostGIS. Verify `GET /api/terrain/status`, `GET /api/data-sources`, `GET /api/exposure/assets` and `GET /api/exposure/summary`. The map has controls for elevation, slope, boundary and infrastructure. Keep downloaded data in the ignored `data` folders. Preserve manifests when sharing derived results.

## Pilot verification

The public GLO-30 tile N32 E077 covered 100% of the illustrative polygon. The source grid was 1 arcsecond and the projected grid approximately 27.30 m. Derived elevation ranged from 1,716.22 to 4,939.88 m and mean slope was 30.45°. The source supplied no elevation unit or NoData tag. Product documentation identifies elevations in metres and the processing command explicitly confirms those units.

The Geofabrik Northern Zone extract yielded 3,328 clipped features in the validation database: 1,188 roads, 57 bridges, 234 waterways, 10 healthcare features, 7 schools, 1,801 buildings and 31 settlements. A second import retained 3,328 distinct IDs. All current geometries were covered by the pilot boundary. Counts describe mapped features and include separately mapped objects that may represent the same place.

The validation used a separate native PostgreSQL 18/PostGIS 3.7 database and a non-superuser role. Configure your own database URL for normal use. Manifests record the actual download times and checksums. Geofabrik's `latest` URL changes over time, so archive the PBF and manifest together for exact reproduction.

The validation found 3,328 valid current geometries in EPSG:4326 and zero outside the polygon. Geography distance from the pilot centre at 77.185° E, 32.25° N to the nearest mapped feature was 8.24 m. Intersecting feature pairs returned true with 0 m distance. The 2 km buffer around HC-002 returned 1,402 features. The geometry and geography GiST indexes were present. Reimporting and restarting PostgreSQL retained 3,328 distinct current IDs.

## Restart and test

Run from the project root in two PowerShell terminals. Configure the private `backend/.env` with the local PostgreSQL URL before starting. Keep credentials out of commands and Git.

```powershell
# Backend terminal
Set-Location backend
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

```powershell
# Frontend terminal
Set-Location frontend
npm install
Copy-Item .env.local.example .env.local -ErrorAction SilentlyContinue
npm run dev
```

From the project root, run the checks below. Set `POSTGIS_TEST_DATABASE_URL` privately to a test database URL with PostGIS and permission to create schemas. The tests remove only their own temporary schemas.

```powershell
Set-Location backend
python -m pytest -q
Set-Location ..\frontend
npm run typecheck
npm run lint
npm run test
npm run test:contracts
npm run build
```

The default frontend URL is [http://localhost:3000](http://localhost:3000). Check [http://localhost:8000/api/health](http://localhost:8000/api/health) for the selected driver and PostGIS version.
