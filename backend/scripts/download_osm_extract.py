"""Download the public Geofabrik Northern Zone extract for local filtering."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
URL = "https://download.geofabrik.de/asia/india/northern-zone-latest.osm.pbf"


def main():
    target = ROOT / "data" / "raw" / "northern-zone-latest.osm.pbf"
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with httpx.stream("GET", URL, follow_redirects=True, timeout=httpx.Timeout(180, connect=20)) as response:
        response.raise_for_status()
        with partial.open("wb") as output:
            for chunk in response.iter_bytes(1024 * 1024):
                output.write(chunk)
        modified = response.headers.get("last-modified")
    partial.replace(target)
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    target.with_suffix(".json").write_text(json.dumps({"source_url": URL, "provider": "Geofabrik / OpenStreetMap contributors", "license": "ODbL 1.0", "downloaded_at": datetime.now(timezone.utc).isoformat(), "source_last_modified": modified, "sha256": digest, "bytes": target.stat().st_size}, indent=2), encoding="utf-8")
    print(f"Downloaded {target.stat().st_size} bytes to {target}")


if __name__ == "__main__":
    main()
