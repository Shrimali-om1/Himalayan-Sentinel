"""Initialize the configured native database and reuse the local provider files."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.storage import store
from app.services import current_osm, current_terrain


def main():
    if store.backend != "postgresql+postgis":
        raise SystemExit("Configure native PostgreSQL with configure_postgres.ps1 first.")
    if store.health()["status"] != "connected":
        raise SystemExit("Native PostgreSQL/PostGIS is unavailable. Configure the private password first. No changes made.")
    with store.connection() as conn:
        identity = conn.execute("SELECT current_user AS role,current_database() AS db,inet_server_port() AS port,rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()
    if identity != {"role": "sentinel_user", "db": "himalayan_sentinel", "port": 5432, "rolsuper": False}:
        raise SystemExit("Expected native himalayan_sentinel on port 5432 as non-superuser sentinel_user.")
    store.initialize()
    scripts = ROOT / "backend" / "scripts"
    raw = ROOT / "data" / "raw"
    dem = raw / "copernicus-glo30" / "Copernicus_DSM_COG_10_N32_00_E077_00_DEM.tif"
    manifest = raw / "copernicus-glo30" / "manifest.json"
    if not current_terrain(store):
        if not dem.is_file() or not manifest.is_file():
            raise SystemExit("Local DEM or manifest missing. See docs/GEOSPATIAL_DATA.md.")
        subprocess.run([sys.executable, str(scripts / "process_dem.py"), str(dem), "--source",
                        "Copernicus DEM GLO-30 Public", "--manifest", str(manifest), "--confirm-metres"], check=True,
                       stdout=subprocess.DEVNULL)
        print("Processed local DEM for the active boundary.")
    else:
        print("Terrain already matches the active boundary.")
    if current_osm(store) is not True:
        extract = raw / "northern-zone-latest.osm.pbf"
        manifest = raw / "northern-zone-latest.osm.json"
        if not extract.is_file() or not manifest.is_file():
            raise SystemExit("Local OSM extract or manifest missing. See docs/GEOSPATIAL_DATA.md.")
        subprocess.run([sys.executable, str(scripts / "import_osm.py"), str(extract), "--manifest", str(manifest)], check=True)
    else:
        print("OSM already matches the active boundary.")
    print("Native integration ready. Run check_local_integration.py --native.")


if __name__ == "__main__":
    main()
