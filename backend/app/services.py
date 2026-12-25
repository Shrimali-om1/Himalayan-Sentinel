from __future__ import annotations

import math
import asyncio
import copy
import logging
from datetime import datetime, timedelta, timezone

import httpx

from .config import settings
from .demo_data import data_sources, disaster_chain, hazard_cells, infrastructure_assets, weather_summary
from .storage import store

logger = logging.getLogger(__name__)


def current_terrain(storage):
    from pathlib import Path
    from .geodata import boundary_fingerprint
    terrain = storage.terrain()
    if not terrain:
        return None
    areas = storage.study_areas()
    fingerprint = terrain.get("metadata", {}).get("boundary_fingerprint")
    if not areas or not fingerprint or fingerprint != boundary_fingerprint(areas[0]["boundary"]):
        return None
    metadata = terrain["metadata"]
    paths = [metadata.get("elevation_file"), metadata.get("slope_file"), *(metadata.get("previews") or {}).values()]
    if not all(path and Path(path).is_file() for path in paths):
        return None
    return terrain


def current_osm(storage):
    """Return whether the stored OSM snapshot matches the active boundary."""
    from .geodata import boundary_fingerprint
    source = storage.source("osm")
    if not source:
        return None
    metadata = source.get("metadata") or {}
    if isinstance(metadata, str):
        import json
        metadata = json.loads(metadata)
    fingerprint = (metadata.get("provenance") or {}).get("boundary_fingerprint")
    if not fingerprint:
        return False if source.get("classification") == "real provider data" else None
    areas = storage.study_areas()
    return bool(areas and fingerprint == boundary_fingerprint(areas[0]["boundary"]))


def current_real_osm(storage):
    source = storage.source("osm") or {}
    return source.get("classification") == "real provider data" and current_osm(storage) is True


async def screening_cells(storage=None) -> list[dict]:
    """Use derived slope and a shared forecast only when both inputs are available."""
    cells = hazard_cells()
    storage = storage or store
    terrain = current_terrain(storage)
    stats = (terrain or {}).get("metadata", {}).get("cell_statistics", {})
    if not stats:
        if storage.terrain() or not settings.demo_mode:
            return [{**cell, "rainfall_component": None, "terrain_component": None, "screening_score": None,
                     "screening_classification": "unavailable", "classification": "no current inputs",
                     "method": "Process terrain for the current boundary to calculate screening."} for cell in cells]
        return cells  # Explicitly labelled deterministic demo fixture.
    from shapely.geometry import shape
    centroid = shape(storage.study_areas()[0]["boundary"]).centroid
    weather = await get_open_meteo_weather(centroid.y, centroid.x)
    rain = weather.get("rainfall_72h_mm") if weather.get("status") == "connected" else None
    result = []
    for cell in cells:
        stat = stats.get(cell["id"], {})
        slope = stat.get("slope_mean_degrees") if stat.get("valid_pixels", 0) else None
        rainfall_component = min(100, rain / 150 * 100) if rain is not None else None
        terrain_component = min(100, slope / 60 * 100) if slope is not None else None
        score = calculate_screening_score(rainfall_component, terrain_component)
        level = ("high" if score >= 65 else "moderate" if score >= 40 else "low") if score is not None else "unavailable"
        result.append({**cell, "rainfall_component": rainfall_component, "terrain_component": terrain_component,
                       "screening_score": score, "screening_classification": level,
                       "classification": "derived screening with illustrative locations", "terrain_statistics": stat,
                       "rainfall_source": weather.get("classification", "unavailable"),
                       "data_completeness": "Shared forecast at study centroid and mean slope within 250 m; screening points are illustrative.",
                       "method": "Experimental heuristic: 72h forecast scaled to 150 mm and slope scaled to 60 degrees, each capped at 100. Weighted 45% rainfall and 55% slope. Thresholds are uncalibrated."})
    return result


async def analytical_screening(storage, method=None, grid_meters=None):
    """Current boundary grid, with shared retrospective model context."""
    from .analysis import GRID_METERS, explain, grid_cells, raster_grid, validate_method
    from .geodata import boundary_fingerprint
    from shapely.geometry import shape
    m = validate_method(method)
    size = grid_meters or settings.analysis_grid_meters
    areas = storage.study_areas()
    if not areas:
        return {"cells": [], "status": "unavailable"}
    boundary = areas[0]["boundary"]
    terrain = current_terrain(storage)
    centroid = shape(boundary).centroid
    weather = await get_open_meteo_weather(centroid.y, centroid.x)
    fresh = False
    model_fresh = False
    try:
        retrieved = datetime.fromisoformat(weather["retrieved_at"].replace("Z", "+00:00"))
        fresh = timedelta(0) <= datetime.now(timezone.utc) - retrieved <= timedelta(hours=6)
        model_time = datetime.fromisoformat(weather["current"]["time"].replace("Z", "+00:00"))
        if model_time.tzinfo is None:
            model_time = model_time.replace(tzinfo=timezone.utc)
        model_fresh = timedelta(0) <= datetime.now(timezone.utc) - model_time <= timedelta(hours=6)
    except (KeyError, ValueError, TypeError):
        pass
    rain = weather.get("rainfall_72h_mm") if weather.get("status") == "connected" and fresh and model_fresh else None
    cells = await asyncio.to_thread(raster_grid, boundary, terrain["metadata"], size) if terrain else grid_cells(boundary, size)
    results = []
    for cell in cells:
        stat = cell.get("terrain_statistics", {})
        explanation = explain(rain, stat.get("slope_mean_degrees"), stat.get("coverage_fraction"), m)
        explanation["explanation"]["provenance"] = {
            "weather": weather.get("classification"), "weather_retrieved_at": weather.get("retrieved_at"), "weather_fresh": fresh,
            "model_time": (weather.get("current") or {}).get("time"), "model_time_fresh": model_fresh,
            "terrain": (terrain or {}).get("source"), "terrain_retrieved_at": (terrain or {}).get("retrieved_at"),
            "weather_location": {"latitude": centroid.y, "longitude": centroid.x},
            "past_24h_mm": weather.get("rainfall_24h_mm"),
            "forecast_next_24h_mm": weather.get("forecast_24h_mm")}
        results.append({**cell, **explanation, "classification": "derived screening with illustrative thresholds",
                        "method": "Experimental, uncalibrated 72h model rainfall and mean slope heuristic.",
                        "data_completeness": explanation["explanation"]["completeness"]})
    return {"cells": results, "status": "available" if terrain and rain is not None else "incomplete",
            "boundary_fingerprint": boundary_fingerprint(boundary), "grid_meters": size, "method": m,
            "weather": {k: weather.get(k) for k in ("status", "classification", "retrieved_at", "rainfall_24h_mm", "rainfall_72h_mm", "forecast_24h_mm")},
            "terrain": {"source": (terrain or {}).get("source"), "retrieved_at": (terrain or {}).get("retrieved_at")},
            "notice": "Experimental uncalibrated screening; not a landslide probability or warning."}

_weather_cache: dict[tuple[float, float], tuple[datetime, dict]] = {}
_weather_lock = asyncio.Lock()


def haversine_meters(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    """Great-circle point distance for demo fallback. Production uses ST_DWithin in PostGIS."""
    radius = 6_371_000
    phi_a, phi_b = math.radians(lat_a), math.radians(lat_b)
    delta_phi, delta_lambda = math.radians(lat_b - lat_a), math.radians(lon_b - lon_a)
    value = math.sin(delta_phi / 2) ** 2 + math.cos(phi_a) * math.cos(phi_b) * math.sin(delta_lambda / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(1 - value))


def calculate_screening_score(rainfall_component: float | None, terrain_component: float | None) -> float | None:
    """Return the documented 45/55 heuristic score, or None when an input is missing."""
    if rainfall_component is None or terrain_component is None:
        return None
    if not 0 <= rainfall_component <= 100 or not 0 <= terrain_component <= 100:
        raise ValueError("Screening components must be between 0 and 100.")
    return round(rainfall_component * 0.45 + terrain_component * 0.55)


async def get_open_meteo_weather(latitude: float = 32.2396, longitude: float = 77.1887) -> dict:
    """Fetch provider-labelled forecast data. Failures are returned as availability metadata."""
    key = (round(latitude, 4), round(longitude, 4))
    async with _weather_lock:
        cached = _weather_cache.get(key)
        if cached and datetime.now(timezone.utc) - cached[0] < timedelta(minutes=15):
            return copy.deepcopy({**cached[1], "cache": "hit"})
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "precipitation",
        "hourly": "precipitation",
        "past_days": 3,
        "forecast_days": 3,
        "timezone": "UTC",
    }
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("hourly"), dict) or not isinstance(payload["hourly"].get("time"), list) or not isinstance(payload["hourly"].get("precipitation"), list):
            raise ValueError("Open-Meteo response is missing hourly time-series arrays.")
        times = payload["hourly"]["time"]
        values = payload["hourly"]["precipitation"]
        if len(times) != len(values) or not times:
            raise ValueError("Open-Meteo response has mismatched or empty hourly values.")
        rows = [{"time": time, "precipitation_mm": amount} for time, amount in zip(times, values)]
        current_payload = payload.get("current") if isinstance(payload.get("current"), dict) else {}
        current_time = datetime.fromisoformat(current_payload["time"].replace("Z", "+00:00"))
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
        # Provider timestamps are requested in UTC; precipitation values are preceding-hour sums.
        parsed = []
        for row in rows:
            instant = datetime.fromisoformat(str(row["time"]).replace("Z", "+00:00"))
            parsed.append((instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant, row["precipitation_mm"]))

        def total(start: datetime, end: datetime, expected_hours: int) -> tuple[float | None, bool]:
            entries = [(instant, value) for instant, value in parsed if start < instant <= end]
            present = [float(value) for _, value in entries if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0]
            complete = len(entries) == expected_hours and len({instant for instant, _ in entries}) == expected_hours and len(present) == len(entries)
            return (round(sum(present), 2) if complete else None), complete

        rainfall_24h, complete_24h = total(current_time - timedelta(hours=24), current_time, 24)
        rainfall_72h, complete_72h = total(current_time - timedelta(hours=72), current_time, 72)
        forecast_24h, complete_forecast = total(current_time, current_time + timedelta(hours=24), 24)
        result = {
            "status": "connected", "classification": "forecast/model product", "provider": "Open-Meteo Forecast API",
            "source_url": "https://open-meteo.com/en/docs", "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "timezone": payload.get("timezone", "UTC"), "units": payload.get("hourly_units", {}).get("precipitation", "mm"),
            "location": {"latitude": latitude, "longitude": longitude}, "current": current_payload, "hourly": rows,
            "rainfall_24h_mm": rainfall_24h, "rainfall_72h_mm": rainfall_72h, "forecast_24h_mm": forecast_24h,
            "completeness": {"past_24h_complete": complete_24h, "past_72h_complete": complete_72h, "forecast_24h_complete": complete_forecast},
            "notice": "Provider forecast/model output. It is not represented as a physical ground-station observation.",
        }
        result["cache"] = "miss"
        try:
            store.record_weather(result)
            result["persistence_status"] = "stored"
        except Exception:
            logger.exception("Live weather was retrieved but could not be persisted")
            result["persistence_status"] = "unavailable"
        async with _weather_lock:
            _weather_cache[key] = (datetime.now(timezone.utc), copy.deepcopy(result))
        return result
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        return {
            "status": "unavailable", "classification": "no data", "provider": "Open-Meteo Forecast API",
            "source_url": "https://open-meteo.com/en/docs", "error": "Live provider request failed or timed out.",
            "notice": "No live weather output is substituted. Use the clearly labelled demo fixture to explore the interface.",
        }


def exposure_summary(cell_id: str = "HC-002", buffer_meters: float = 2000, asset_rows: list[dict] | None = None, cells: list[dict] | None = None, provider_data: bool = False) -> dict:
    cell = next((item for item in (cells if cells is not None else hazard_cells()) if item["id"] == cell_id), None)
    if not cell:
        raise ValueError("Unknown hazard cell")
    lon, lat = cell["geometry"]["coordinates"]
    exposed = []
    available_assets = asset_rows if asset_rows is not None else infrastructure_assets()
    for asset in available_assets:
        geometry = asset["geometry"]
        if "distance_meters" in asset:
            distance = asset["distance_meters"]
        else:
            try:
                from pyproj import Transformer
                from shapely.geometry import Point, shape
                from shapely.ops import transform
                project = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform
                distance = round(transform(project, shape(geometry)).distance(transform(project, Point(lon, lat))))
            except (ImportError, ValueError, TypeError):
                coordinates = geometry.get("coordinates", [])
                stack = [coordinates]
                points = []
                while stack:
                    part = stack.pop()
                    if isinstance(part, list) and len(part) >= 2 and all(isinstance(v, (int, float)) for v in part[:2]):
                        points.append(part[:2])
                    elif isinstance(part, list):
                        stack.extend(part)
                if not points:
                    continue
                distance = min(round(haversine_meters(lat, lon, point[1], point[0])) for point in points)
        if distance <= buffer_meters:
            exposed.append({**asset, "distance_meters": distance, "relationship": f"Within {buffer_meters:,} m illustrative analysis buffer"})
    categories: dict[str, int] = {}
    for asset in exposed:
        categories[asset["category"]] = categories.get(asset["category"], 0) + 1
    return {
        "hazard_cell": cell, "buffer_meters": buffer_meters, "assets": exposed, "category_counts": categories,
        "classification": "derived from provider data" if provider_data or any(a.get("classification") == "real provider data" for a in available_assets) else "illustrative derived analysis",
        "method": "PostGIS geography distance when supplied by the spatial store, otherwise projected geometry distance in WGS 84 / UTM zone 43N with a great-circle vertex fallback. Proximity screening does not estimate damage.",
        "notice": "OSM coverage can be incomplete. Assets in this buffer are proximity matches, not confirmed impacts." if provider_data or any(a.get("classification") == "real provider data" for a in available_assets) else "DEMO DATA — NOT A LIVE OBSERVATION. This is a screening proximity result, not a damage estimate.",
    }


def calculate_scenario(rainfall_adjustment: float, cells: list[dict] | None = None) -> dict:
    multiplier = 1 + rainfall_adjustment / 100
    computed = []
    for cell in cells if cells is not None else hazard_cells():
        if cell["rainfall_component"] is None or cell["terrain_component"] is None:
            computed.append({**cell, "baseline_score": cell["screening_score"], "adjusted_rainfall_component": None, "scenario_score": None, "scenario_classification": "unavailable"})
            continue
        adjusted_rain = min(100, round(cell["rainfall_component"] * multiplier))
        score = calculate_screening_score(adjusted_rain, cell["terrain_component"])
        category = "high" if score >= 65 else "moderate" if score >= 40 else "low"
        computed.append({**cell, "baseline_score": cell["screening_score"], "adjusted_rainfall_component": adjusted_rain, "scenario_score": score, "scenario_classification": category})
    return {
        "rainfall_adjustment_percent": rainfall_adjustment, "cells": computed,
        "summary": {"high": sum(c["scenario_classification"] == "high" for c in computed), "moderate": sum(c["scenario_classification"] == "moderate" for c in computed), "low": sum(c["scenario_classification"] == "low" for c in computed)},
        "classification": "SIMULATED SCENARIO", "thresholds": {"high": ">=65", "moderate": "40–64", "low": "<40", "classification": "illustrative only"},
        "method": "Rainfall component multiplied by scenario assumption, then combined with the baseline terrain component (45/55 weighting). Locations and cutoffs are illustrative. Not a forecast or probability.",
    }


def source_catalog() -> list[dict]:
    return data_sources()


def chain_data() -> dict:
    return disaster_chain()

