"""Validate a local DEM and derive a slope GeoTIFF for the current pilot area."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.storage import store
from app.terrain import process_dem


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dem", help="Existing licensed .tif/.tiff file")
    parser.add_argument("--source", default="Manually supplied GeoTIFF", help="Dataset/provider provenance label")
    parser.add_argument("--manifest", type=Path, help="Source manifest with provenance and license")
    parser.add_argument("--confirm-metres", action="store_true", help="Confirm source elevation values are in metres")
    args = parser.parse_args()
    store.initialize()
    areas = store.study_areas()
    if not areas:
        raise SystemExit("No study area is configured. Seed the demo or import a reviewed boundary first.")
    root = Path(__file__).resolve().parents[2]
    if not args.confirm_metres:
        raise SystemExit("Confirm the source elevation units with --confirm-metres before calculating slope.")
    provenance = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None
    if provenance and provenance.get("tiles"):
        tile = next((t for t in provenance["tiles"] if t.get("file") == Path(args.dem).name), None)
        if not tile:
            raise SystemExit("DEM file is not listed in the supplied manifest.")
        with Path(args.dem).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != tile.get("sha256"):
                raise SystemExit("DEM SHA-256 does not match the manifest.")
    from app.geodata import boundary_fingerprint
    fingerprint = boundary_fingerprint(areas[0]["boundary"])
    output = root / "data" / "processed" / fingerprint
    metadata = process_dem(args.dem, areas[0]["boundary"], output)
    metadata["boundary_fingerprint"] = fingerprint
    metadata["source"] = args.source
    metadata["elevation_units"] = "metres (operator confirmed)"
    if provenance:
        metadata["provenance"] = provenance
    from app.demo_data import hazard_cells
    from app.terrain import cell_statistics
    metadata["cell_statistics"] = cell_statistics(metadata["elevation_file"], metadata["slope_file"], hazard_cells())
    store.save_terrain(metadata["dataset_name"], metadata["slope_file"], metadata)
    (output / "terrain_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()

