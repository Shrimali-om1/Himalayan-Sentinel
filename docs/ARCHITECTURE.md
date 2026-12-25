# Architecture

Regional ingestion uses `download_copernicus.py`, `process_dem.py`, and `import_osm.py`. Raster products and previews live in `data/processed`. PostGIS stores provenance, terrain summaries and clipped infrastructure geometries. The API serves terrain previews and computes experimental screening from local slope summaries and the shared forecast when available. See [Regional geospatial data](GEOSPATIAL_DATA.md).

```mermaid
flowchart LR
  UI[Next.js / React / MapLibre] -->|JSON over HTTP| API[FastAPI]
  API --> STORE[(SQLite demo fallback)]
  API -. optional production path .-> PG[(PostgreSQL + PostGIS)]
  API --> WEATHER[Open-Meteo Forecast API]
  IMPORT[Regional import scripts] --> PG
  OSM[Geofabrik / Overpass] --> IMPORT
  DEM[Copernicus GeoTIFF] --> IMPORT
  IMPORT --> RASTER[Local raster products]
  API --> RASTER
```

The frontend does not hold provider credentials. It renders a live map only when the public style service is reachable and otherwise shows an explicit fallback. The FastAPI API is modular by capability and returns provenance classification with each analytical output.

The default storage is the SQLite demo fallback. When `DATABASE_URL` selects PostgreSQL, the API uses `PostgresStore` in `backend/app/storage.py`, applies pending PostGIS migrations at startup, persists geometries, and uses PostGIS geography queries such as `ST_DWithin` for exposure. SQLite uses a great-circle point-distance fallback. The adapter and spatial queries were verified against an isolated PostgreSQL 18/PostGIS 3.7 database.

