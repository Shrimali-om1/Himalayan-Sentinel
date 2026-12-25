"""Import a local OSM PBF or OSM-ID GeoJSON into the selected study area."""
import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.geodata import boundary_fingerprint, read_geojson, read_pbf
from app.storage import store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--manifest", type=Path, required=True, help="Source provenance JSON")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not manifest.get("source_url") or not manifest.get("downloaded_at"):
        raise SystemExit("Manifest must include source_url and downloaded_at.")
    if manifest.get("sha256"):
        with args.file.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["sha256"]:
                raise SystemExit("Input SHA-256 does not match the manifest.")
    store.initialize()
    boundary = store.study_areas()[0]["boundary"]
    area = shape(boundary)
    reader = read_pbf if args.file.suffix.lower() == ".pbf" else read_geojson
    records = reader(args.file, area, "OpenStreetMap / Geofabrik", manifest["downloaded_at"])
    if not records:
        raise SystemExit("No valid matching features found. Existing records were not changed.")
    store.record_osm_ingestion(records, manifest["source_url"], {**manifest, "boundary_fingerprint": boundary_fingerprint(boundary)})
    print(json.dumps({"count": len(records), "categories": dict(Counter(r["category"] for r in records)), "bounds_epsg4326": list(area.bounds)}, indent=2))


if __name__ == "__main__": main()
