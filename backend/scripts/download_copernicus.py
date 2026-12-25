"""Download the public Copernicus GLO-30 tiles covering the configured study area."""
import hashlib
import json
import math
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import httpx
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.storage import store

BUCKET = "https://copernicus-dem-30m.s3.amazonaws.com/"
LICENSE = "https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM"


def main():
    store.initialize()
    area = store.study_areas()[0]
    west, south, east, north = shape(area["boundary"]).bounds
    tiles = [(lat, lon) for lat in range(math.floor(south), math.ceil(north)) for lon in range(math.floor(west), math.ceil(east))]
    if len(tiles) > 16:
        raise SystemExit("Study area exceeds the 16 tile download limit.")
    target = ROOT / "data" / "raw" / "copernicus-glo30"
    target.mkdir(parents=True, exist_ok=True)
    manifest = []
    with httpx.Client(timeout=httpx.Timeout(120, connect=15), follow_redirects=True) as client:
        for lat, lon in tiles:
            ns = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00"
            ew = f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00"
            prefix = f"Copernicus_DSM_COG_10_{ns}_{ew}_DEM/"
            response = client.get(BUCKET, params={"list-type": 2, "prefix": prefix})
            response.raise_for_status()
            tree = ET.fromstring(response.content)
            keys = [entry.find("{*}Key").text for entry in tree.findall("{*}Contents")]
            key = next((k for k in keys if k == prefix + f"Copernicus_DSM_COG_10_{ns}_{ew}_DEM.tif"), None)
            if not key:
                raise SystemExit(f"Public DEM tile unavailable for {ns} {ew}.")
            url = BUCKET + key
            path = target / Path(key).name
            if not path.exists():
                partial = path.with_suffix(".part")
                with client.stream("GET", url) as stream, partial.open("wb") as out:
                    stream.raise_for_status()
                    for chunk in stream.iter_bytes(1024 * 1024):
                        out.write(chunk)
                partial.replace(path)
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            manifest.append({"file": path.name, "url": url, "sha256": digest, "bytes": path.stat().st_size,
                             "downloaded_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()})
    (target / "manifest.json").write_text(json.dumps({"dataset": "Copernicus DEM GLO-30 Public", "provider": "European Union / ESA, distributed via AWS Open Data", "license_url": LICENSE, "study_bounds_epsg4326": [west, south, east, north], "tiles": manifest}, indent=2), encoding="utf-8")
    print(f"Downloaded or cached {len(manifest)} tile(s) in {target}")


if __name__ == "__main__":
    main()
