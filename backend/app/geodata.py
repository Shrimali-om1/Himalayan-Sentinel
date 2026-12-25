"""Bounded, provenance-preserving import of OSM extracts and GeoJSON."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path

from shapely.geometry import shape, mapping, Point, LineString
from shapely.geometry import box
from shapely.validation import make_valid


def boundary_fingerprint(boundary: dict) -> str:
    """Stable identity for the exact configured GeoJSON boundary."""
    return hashlib.sha256(json.dumps(boundary, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def category_for(tags: dict) -> str | None:
    if tags.get("bridge") and tags["bridge"] != "no": return "bridge"
    if tags.get("highway"): return "road"
    if tags.get("waterway") or tags.get("natural") == "water": return "river"
    if tags.get("amenity") in {"hospital", "clinic", "doctors"}: return "healthcare"
    if tags.get("amenity") == "school": return "school"
    if tags.get("place") in {"city", "town", "village", "hamlet"}: return "settlement"
    if tags.get("building") and tags["building"] != "no": return "building"
    return None


def normalized_feature(osm_id: str, tags: dict, geometry, boundary, source: str, timestamp: str):
    category = category_for(tags)
    if not category or not geometry or geometry.is_empty: return None
    if geometry.geom_type not in {"Point", "LineString", "Polygon", "MultiPolygon", "MultiLineString"}: return None
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    if not geometry.intersects(boundary): return None
    geometry = geometry.intersection(boundary)
    if geometry.is_empty or geometry.geom_type not in {"Point", "LineString", "Polygon", "MultiPolygon", "MultiLineString"}: return None
    if not geometry.is_valid: return None
    return {"id": osm_id, "source_id": osm_id, "category": category, "name": tags.get("name", f"{category.title()} {osm_id}"),
            "geometry": mapping(geometry), "attributes": tags, "source": source, "retrieved_at": timestamp,
            "classification": "real provider data"}


def read_geojson(path: Path, boundary, source: str, timestamp: str) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError("Expected an EPSG:4326 GeoJSON FeatureCollection.")
    if payload.get("crs"):
        raise ValueError("Use RFC 7946 GeoJSON in WGS84 longitude/latitude without a crs member.")
    records = {}
    for feature in payload["features"]:
        props = feature.get("properties") or {}
        osm_id = str(props.get("osm_id") or feature.get("id") or "")
        if not osm_id.startswith(("node/", "way/", "relation/")) or not osm_id.split("/")[1].isdigit():
            raise ValueError("Every feature needs an original OSM id such as way/123.")
        tags = props.get("tags", props)
        if not isinstance(tags, dict):
            raise ValueError("OSM tags must be an object.")
        geometry = shape(feature["geometry"])
        if not geometry.is_empty and (geometry.bounds[0] < -180 or geometry.bounds[2] > 180 or geometry.bounds[1] < -90 or geometry.bounds[3] > 90):
            raise ValueError("GeoJSON coordinates must be WGS84 longitude/latitude.")
        record = normalized_feature(osm_id, tags, geometry, boundary, source, timestamp)
        if record: records[osm_id] = record
    return list(records.values())


def read_pbf(path: Path, boundary, source: str, timestamp: str) -> list[dict]:
    """Read spatially filtered OSM layers using GDAL's native OSM driver."""
    import re
    import pyogrio
    import shapely

    # GDAL exposes non-standard OSM tags as an escaped hstore string.
    tag_pattern = re.compile(r'"((?:[^"\\]|\\.)*)"=>(?:"((?:[^"\\]|\\.)*)"|NULL)')
    def unescape(value):
        return re.sub(r"\\(.)", r"\1", value)

    records = {}
    for layer in ("points", "lines", "multilinestrings", "multipolygons"):
        meta, _, geometries, fields = pyogrio.raw.read(path, layer=layer, bbox=boundary.bounds)
        if geometries is None:
            continue
        for i, geometry in enumerate(shapely.from_wkb(geometries)):
            if geometry is None:
                continue
            props = {str(key): str(values[i]) for key, values in zip(meta["fields"], fields)
                     if values[i] is not None and str(values[i]) not in {"nan", ""}}
            way_id = props.pop("osm_way_id", None)
            osm_id = way_id or props.pop("osm_id", None)
            props.pop("osm_id", None)
            if not osm_id or not osm_id.isdigit():
                continue
            other = props.pop("other_tags", "")
            tags = {unescape(k): unescape(v) for k, v in tag_pattern.findall(other) if v}
            tags.update({k: v for k, v in props.items() if k != "z_order"})
            kind = "node" if layer == "points" else "way" if layer == "lines" or way_id else "relation"
            identifier = f"{kind}/{osm_id}"
            record = normalized_feature(identifier, tags, geometry, boundary, source, timestamp)
            if record:
                records[identifier] = record
    return list(records.values())
