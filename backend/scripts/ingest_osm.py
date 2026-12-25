"""Fetch a bounded pilot OSM feature set. Run from backend/."""
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from shapely.geometry import shape, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.geodata import boundary_fingerprint, normalized_feature
from app.osm import parse_overpass_elements
from app.storage import store

ENDPOINT = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
USER_AGENT = "HimalayanSentinelAcademicPrototype/0.1 (bounded pilot)"


def fetch(query: str) -> dict:
    for attempt in range(3):
        try:
            response = httpx.post(ENDPOINT, data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=50)
            if response.status_code in {429, 502, 503, 504} and attempt < 2:
                retry = response.headers.get("Retry-After", "")
                time.sleep(min(60, max(5 * 2**attempt, int(retry) if retry.isdigit() else 0)))
                continue
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list) or payload.get("remark"):
                raise ValueError("Overpass returned an incomplete or invalid response.")
            return payload
        except httpx.RequestError:
            if attempt == 2:
                raise
            time.sleep(5 * 2**attempt)
    raise RuntimeError("Overpass retry limit reached.")


def main():
    store.initialize()
    boundary = store.study_areas()[0]["boundary"]
    area = shape(boundary)
    west, south, east, north = area.bounds
    if (east-west) * (north-south) > 0.05:
        raise SystemExit("Study area exceeds the public Overpass pilot limit. Import a local extract instead.")
    bbox = f"{south},{west},{north},{east}"
    filters = ['["highway"]', '["bridge"]', '["waterway"]', '["natural"="water"]',
               '["amenity"~"^(hospital|clinic|doctors|school)$"]', '["building"]',
               '["place"~"^(city|town|village|hamlet)$"]']
    records = {}
    now = datetime.now(timezone.utc).isoformat()
    try:
        for tag in filters:
            payload = fetch(f"[out:json][timeout:40];nwr{tag}({bbox});out geom;")
            for row in parse_overpass_elements(payload, now):
                normalized = normalized_feature(row["id"], row["attributes"], shape(row["geometry"]), area, row["source"], now)
                if normalized:
                    records[row["id"]] = normalized
            time.sleep(2)
    except (httpx.HTTPError, ValueError) as exc:
        raise SystemExit(f"Overpass retrieval failed. No records stored. Use a local extract if the service remains unavailable. {exc}") from exc
    if not records:
        raise SystemExit("No matching records returned. Existing data was left unchanged.")
    store.record_osm_ingestion(list(records.values()), ENDPOINT, {"downloaded_at": now, "bounds_epsg4326": list(area.bounds), "license": "ODbL 1.0", "boundary_fingerprint": boundary_fingerprint(boundary)})
    print(f"Stored {len(records)} clipped OSM features. © OpenStreetMap contributors.")

if __name__ == "__main__":
    main()
