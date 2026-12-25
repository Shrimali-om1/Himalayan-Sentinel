"""Parse bounded Overpass JSON with original identifiers and geometry."""
from __future__ import annotations

from typing import Any
from shapely.geometry import Point, LineString, Polygon, mapping
from shapely.ops import polygonize, unary_union
from .geodata import category_for


def parse_overpass_elements(payload: dict[str, Any], retrieved_at: str) -> list[dict[str, Any]]:
    elements = payload.get("elements")
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no elements array.")
    records = {}
    for element in elements:
        if not isinstance(element, dict):
            continue
        tags = element.get("tags") or {}
        if not isinstance(tags, dict) or not (category := category_for(tags)):
            continue
        kind, number = element.get("type"), element.get("id")
        if kind not in {"node", "way", "relation"} or not isinstance(number, int):
            continue
        def coordinates(items):
            return [(p["lon"], p["lat"]) for p in items if isinstance(p, dict) and "lon" in p and "lat" in p]
        try:
            if kind == "node" and "lat" in element and "lon" in element:
                geom = Point(element["lon"], element["lat"])
            elif kind == "way":
                coords = coordinates(element.get("geometry") or [])
                if len(coords) < 2:
                    continue
                area = coords[0] == coords[-1] and len(coords) >= 4 and (tags.get("building") or tags.get("natural") == "water" or tags.get("place") or tags.get("amenity"))
                geom = Polygon(coords) if area else LineString(coords)
            elif kind == "relation":
                outer, inner = [], []
                for member in element.get("members") or []:
                    coords = coordinates(member.get("geometry") or [])
                    if len(coords) >= 2:
                        (inner if member.get("role") == "inner" else outer).append(LineString(coords))
                if tags.get("type") in {"multipolygon", "boundary"}:
                    polygons = list(polygonize(unary_union(outer))) if outer else []
                    if not polygons:
                        continue
                    geom = unary_union(polygons)
                    holes = list(polygonize(unary_union(inner))) if inner else []
                    if holes:
                        geom = geom.difference(unary_union(holes))
                else:
                    if not outer:
                        continue
                    geom = unary_union(outer + inner)
            else:
                continue
            if geom.is_empty or not geom.is_valid or geom.geom_type not in {"Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}:
                continue
            identifier = f"{kind}/{number}"
            records[identifier] = {"id": identifier, "source_id": identifier, "category": category,
                "name": tags.get("name", f"{category.title()} {identifier}"), "geometry": mapping(geom),
                "source": "OpenStreetMap / Overpass", "retrieved_at": retrieved_at,
                "classification": "real provider data", "attributes": tags}
        except (ValueError, TypeError):
            continue
    return list(records.values())
