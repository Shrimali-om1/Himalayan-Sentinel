"""Check the configured database, active boundary and local artifacts without printing credentials."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.geodata import boundary_fingerprint
from app.storage import store
from app.services import current_osm, current_terrain


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="Require the specified native database and role")
    args = parser.parse_args()
    if args.native and store.backend != "postgresql+postgis":
        raise SystemExit("DATABASE_URL must select native PostgreSQL. Check backend/.env and environment overrides.")
    health = store.health()
    print("Database", json.dumps(health, default=str))
    if health["status"] != "connected":
        raise SystemExit("Connection unavailable. Configure backend/.env with configure_postgres.ps1. No changes made.")
    if args.native:
        with store.connection() as conn:
            identity = conn.execute("SELECT current_user AS role, current_database() AS db, inet_server_port() AS port, rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()
        if identity != {"role": "sentinel_user", "db": "himalayan_sentinel", "port": 5432, "rolsuper": False}:
            raise SystemExit("Connection does not match the required native database and non-superuser role.")
    areas = store.study_areas()
    if not areas:
        raise SystemExit("No active study area. Initialize the configured database first.")
    print("Active boundary", areas[0]["id"], boundary_fingerprint(areas[0]["boundary"]))
    terrain = current_terrain(store)
    print("Terrain current", bool(terrain))
    if terrain:
        m = terrain["metadata"]
        print("Coverage %", m.get("valid_coverage_percent"), "mean slope degrees", m.get("slope_mean_degrees"))
        print("Artifacts present", all(Path(p).is_file() for p in [m["elevation_file"], m["slope_file"], *m["previews"].values()]))
    print("OSM boundary match", current_osm(store))
    print("Stored visible features", len(store.assets()))


if __name__ == "__main__":
    main()
