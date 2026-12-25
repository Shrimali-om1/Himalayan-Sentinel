from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from shapely.geometry import shape

from .config import settings
from .demo_data import DEMO_NOTICE, hazard_cells, weather_summary
from .schemas import AnalyticalScenarioCreate, IncidentCreate, ScenarioCreate, StudyAreaConfigure
from .services import analytical_screening, calculate_scenario, chain_data, current_osm, current_real_osm, current_terrain, exposure_summary, get_open_meteo_weather, screening_cells
from .storage import store


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.initialize()
    yield


app = FastAPI(title="Himalayan Sentinel API", version="0.1.0", description="Experimental compound-hazard screening research prototype. Not an official warning system.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=False, allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type"])


@app.get("/api/health")
def health() -> dict:
    database = store.health()
    sources = {}
    if database["status"] == "connected":
        try:
            sources = {item["id"]: item for item in store.catalog()}
        except Exception:
            database = {**database, "status": "unavailable"}
    healthy = database["status"] == "connected"
    if healthy:
        if store.terrain() and not current_terrain(store):
            sources.setdefault("dem", {})["status"] = "stale or missing artifacts"
        if current_osm(store) is False:
            sources.setdefault("osm", {})["status"] = "stale boundary"
    result = {"status": "healthy" if healthy else "unavailable", "service": "himalayan-sentinel-api", "database": database, "demo_mode": settings.demo_mode, "timestamp": datetime.now(timezone.utc).isoformat(), "external_sources": {"open_meteo": sources.get("open-meteo", {}).get("status", "available on demand"), "osm": sources.get("osm", {}).get("status", "not ingested"), "dem": sources.get("dem", {}).get("status", "not configured")}}
    return result if healthy else JSONResponse(status_code=503, content=result)


@app.get("/api/study-areas")
def list_study_areas() -> dict:
    return {"data": [{**item, "notice": DEMO_NOTICE if item["classification"] == "illustrative" else None} for item in store.study_areas()]}


@app.put("/api/study-areas/configure")
def configure_study_area(payload: StudyAreaConfigure) -> dict:
    geometry = payload.boundary.get("geometry") if payload.boundary.get("type") == "Feature" else payload.boundary
    if not isinstance(geometry, dict) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        raise HTTPException(status_code=422, detail="Boundary must be a GeoJSON Polygon, MultiPolygon, or Feature with one of those geometries.")
    try:
        polygon = shape(geometry)
        west, south, east, north = polygon.bounds
        if polygon.is_empty or not polygon.is_valid or west < 74 or east > 80 or south < 30 or north > 35 or east - west > 1 or north - south > 1:
            raise ValueError
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Study area must be a valid, bounded polygon within the Kullu–Manali pilot guardrails (74–80°E, 30–35°N; at most 1° each direction).") from exc
    item = store.configure_study_area({"name": payload.name, "description": payload.description, "boundary": geometry})
    return {"data": item, "notice": "User-provided study boundary stored in EPSG:4326. Verify its source and coverage before analysis."}


@app.get("/api/study-areas/{area_id}")
def get_study_area(area_id: str) -> dict:
    item = store.study_area(area_id)
    if not item:
        raise HTTPException(status_code=404, detail="Study area not found")
    return {"data": {**item, "notice": DEMO_NOTICE if item["classification"] == "illustrative" else None}}


@app.get("/api/weather/summary")
def weather_demo() -> dict:
    return {"data": weather_summary()}


@app.get("/api/weather/live")
async def weather_live(latitude: float | None = Query(None, ge=30, le=35), longitude: float | None = Query(None, ge=74, le=80)) -> dict:
    if latitude is None or longitude is None:
        area = store.study_areas()[0]
        centroid = shape(area["boundary"]).centroid
        latitude, longitude = centroid.y, centroid.x
    return {"data": await get_open_meteo_weather(latitude, longitude)}


@app.get("/api/terrain/status")
def terrain_status() -> dict:
    terrain = current_terrain(store)
    if terrain:
        return {"data": {"status": "available", "classification": "derived", "dataset": terrain["dataset_name"], "source": terrain["source"], "retrieved_at": terrain["retrieved_at"], **terrain["metadata"]}}
    return {"data": {"status": "not_configured", "classification": "no current terrain dataset", "dataset": None, "notice": "No DEM has been processed for the current boundary. Demo screening terrain values are illustrative only.", "ingestion": "Run python scripts/process_dem.py path/to/dem.tif --confirm-metres from backend/."}}


@app.get("/api/terrain/analysis")
def terrain_analysis() -> dict:
    terrain = current_terrain(store)
    if not terrain:
        return {"data": {"status": "unavailable", "classification": "no derived terrain data", "features": [], "notice": "DEM processing is intentionally not simulated as observed terrain."}}
    return {"data": {"status": "available", "classification": "derived terrain summary", "features": [], "summary": terrain["metadata"], "notice": "Terrain statistics are derived from the processed raster footprint."}}


@app.get("/api/terrain/preview/{layer}")
def terrain_preview(layer: str):
    terrain = current_terrain(store)
    path = (terrain or {}).get("metadata", {}).get("previews", {}).get(layer) if layer in {"elevation", "slope"} else None
    if not path:
        raise HTTPException(status_code=404, detail="Terrain preview unavailable")
    from pathlib import Path
    from .config import ROOT
    resolved = Path(path).resolve()
    if not resolved.is_relative_to((ROOT / "data" / "processed").resolve()) or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Terrain preview unavailable")
    return FileResponse(resolved, media_type="image/png")


@app.get("/api/hazard/screening")
async def hazard_screening() -> dict:
    return {"data": {"cells": await screening_cells(store), "methodology": "Experimental weighted screening heuristic; it is not a landslide probability or official warning.", "formula": "score = 0.45 × rainfall_component + 0.55 × terrain_component", "weights": {"rainfall": 0.45, "terrain": 0.55}, "component_range": [0, 100], "classification_thresholds": {"high": ">=65", "moderate": "40–64", "low": "<40", "classification": "illustrative only"}, "notice": "Screening locations and thresholds are illustrative."}}


@app.get("/api/hazard/cells")
async def hazard_cells_endpoint() -> dict:
    return {"data": await screening_cells(store)}


@app.get("/api/analysis/screening")
async def analysis_screening(grid_meters: int | None = Query(None, ge=1000, le=20000),
                             rainfall_weight: float = Query(0.45, ge=0, le=1),
                             moderate_threshold: int = Query(40, ge=1, le=99),
                             high_threshold: int = Query(65, ge=2, le=100),
                             rainfall_scale_mm: float = Query(150, gt=0),
                             slope_scale_degrees: float = Query(60, gt=0, le=90)):
    try:
        method = {"rainfall_weight": rainfall_weight, "terrain_weight": 1 - rainfall_weight,
                  "moderate_threshold": moderate_threshold, "high_threshold": high_threshold,
                  "rainfall_scale_mm": rainfall_scale_mm, "slope_scale_degrees": slope_scale_degrees}
        return {"data": await analytical_screening(store, method=method, grid_meters=grid_meters)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/analysis/overview")
async def analysis_overview():
    screening = await analytical_screening(store)
    distribution = {level: sum(c["screening_classification"] == level for c in screening["cells"])
                    for level in ("low", "moderate", "high", "unavailable")}
    high = [c["geometry"] for c in screening["cells"] if c["screening_classification"] == "high"]
    exposure = None
    if current_real_osm(store) and hasattr(store, "analytical_exposure") and any(c["screening_score"] is not None for c in screening["cells"]):
        exposure = store.analytical_exposure(high, 0, limit=1)["total"] if high else 0
    return {"data": {"distribution": distribution, "status": screening["status"],
                     "weather": screening.get("weather"), "terrain": screening.get("terrain"),
                     "high_cell_intersecting_features": exposure,
                     "notice": "Unique OSM features intersecting high heuristic screening cells; no damage is inferred."}}


@app.get("/api/analysis/exposure")
async def analysis_exposure(cell_ids: str, buffer_meters: int = Query(2000, ge=0, le=10000),
                            category: str | None = None, offset: int = Query(0, ge=0),
                            limit: int = Query(50, ge=1, le=200),
                            grid_meters: int | None = Query(None, ge=1000, le=20000)):
    if not current_real_osm(store):
        raise HTTPException(409, "A current boundary-matched OSM snapshot is required.")
    try:
        cells = (await analytical_screening(store, grid_meters=grid_meters))["cells"]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    ids = set(cell_ids.split(","))
    selected = [c for c in cells if c["id"] in ids]
    if not ids or len(selected) != len(ids):
        raise HTTPException(404, "Unknown screening cell")
    if not hasattr(store, "analytical_exposure"):
        raise HTTPException(409, "PostGIS is required for analytical exposure.")
    result = store.analytical_exposure([c["geometry"] for c in selected], buffer_meters, category, offset, limit)
    return {"data": {**result, "buffer_meters": buffer_meters, "cell_ids": sorted(ids),
                     "notice": "Unique OSM features within the selected area or buffer. Proximity does not establish damage or disruption."}}


@app.post("/api/analysis/scenarios", status_code=201)
async def analytical_scenario(payload: AnalyticalScenarioCreate):
    from .analysis import scenario_cells, validate_method
    try:
        method = validate_method({"rainfall_weight": payload.rainfall_weight, "terrain_weight": 1 - payload.rainfall_weight,
                                  "moderate_threshold": payload.moderate_threshold, "high_threshold": payload.high_threshold})
        baseline = await analytical_screening(store, grid_meters=payload.grid_meters)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    cells = scenario_cells(baseline["cells"], payload.rainfall_adjustment, method)
    def distribution(key):
        return {level: sum(c[key] == level for c in cells) for level in ("low", "moderate", "high", "unavailable")}
    exposure = None
    if current_real_osm(store) and hasattr(store, "analytical_exposure"):
        exposure = {}
        for label, key in (("baseline", "screening_classification"), ("scenario", "scenario_classification")):
            selected = [c["geometry"] for c in cells if c[key] == "high"]
            exposure[label] = (None if not any(c[key] != "unavailable" for c in cells) else
                               store.analytical_exposure(selected, 0, limit=1)["category_summary"] if selected else [])
    osm_source = (store.source("osm") or {}) if exposure is not None else {}
    osm_snapshot = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                    for k in ("dataset_name", "last_successful_retrieval", "classification", "metadata")
                    if (v := osm_source.get(k)) is not None}
    results = {"cells": cells, "summary": distribution("scenario_classification"),
               "baseline_summary": distribution("screening_classification"), "baseline_snapshot": {
                   k: v for k, v in baseline.items() if k != "cells"}, "scenario_method": method, "exposure_high_cells": exposure,
               "osm_snapshot": osm_snapshot if exposure is not None else None,
               "rainfall_adjustment_percent": payload.rainfall_adjustment, "classification": "SIMULATED SCENARIO",
               "method": "Hypothetical multiplier applied to retrospective model rainfall; terrain fixed. Exposure counts unique features intersecting high screening cells."}
    return {"data": store.add_scenario(payload.name, payload.rainfall_adjustment, results)}


@app.get("/api/analysis/scenarios/{scenario_id}/replay")
def replay_analytical_scenario(scenario_id: int):
    from .analysis import scenario_cells
    saved = store.scenario(scenario_id)
    if not saved:
        raise HTTPException(404, "Scenario not found")
    results = saved["results"]
    if "scenario_method" not in results:
        raise HTTPException(409, "This legacy scenario has no analytical snapshot")
    cells = scenario_cells(results["cells"], saved["rainfall_adjustment"], results["scenario_method"])
    return {"data": {"scenario_id": scenario_id, "cells": cells,
                     "matches_saved_scores": all(a["scenario_score"] == b["scenario_score"] for a, b in zip(cells, results["cells"])),
                     "notice": "Scores replayed from saved inputs. Exposure is not recomputed against current inventory."}}


@app.get("/api/exposure/summary")
async def exposure(cell_id: str = "HC-002", buffer_meters: int = Query(2000, ge=100, le=10_000), category: str | None = None) -> dict:
    if current_osm(store) is False:
        raise HTTPException(status_code=409, detail="OSM data belongs to a different boundary. Reimport for the current study area.")
    try:
        cell = next((item for item in hazard_cells() if item["id"] == cell_id), None)
        if not cell:
            raise ValueError("Unknown hazard cell")
        longitude, latitude = cell["geometry"]["coordinates"]
        if hasattr(store, "assets_within"):
            selected_assets = store.assets_within(longitude, latitude, buffer_meters, category)
        else:
            selected_assets = None
        if selected_assets is None:
            selected_assets = store.assets()
            if category:
                selected_assets = [item for item in selected_assets if item.get("category") == category]
        osm_source = store.source("osm") or {}
        return {"data": exposure_summary(cell_id, buffer_meters, selected_assets, await screening_cells(store),
                                         provider_data=osm_source.get("classification") == "real provider data")}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/exposure/assets")
def assets(category: str | None = None) -> dict:
    if current_osm(store) is False:
        return {"data": [], "meta": {"classification": "unavailable", "notice": "Reimport OSM for the current study boundary."}}
    items = store.assets()
    if category:
        items = [item for item in items if item.get("category") == category]
    real = bool(items) and all(item.get("classification") == "real provider data" for item in items)
    return {"data": items, "meta": {"classification": "real provider data" if real else "illustrative", "attribution": "© OpenStreetMap contributors" if real else None, "notice": "OSM coverage can be incomplete." if real else DEMO_NOTICE}}


@app.get("/api/disaster-chain")
async def disaster_chain() -> dict:
    terrain = current_terrain(store)
    area = shape(store.study_areas()[0]["boundary"]).centroid
    weather = await get_open_meteo_weather(area.y, area.x)
    chain = chain_data()
    chain["classification"] = "evidence and hypothetical relationships"
    chain["notice"] = "No observed landslide, blockage, inundation or service disruption is established."
    return {"data": {**chain, "available_indicators": {
        "terrain_mean_slope_degrees": (terrain or {}).get("metadata", {}).get("slope_mean_degrees"),
        "rainfall_72h_mm": weather.get("rainfall_72h_mm"),
        "rainfall_classification": weather.get("classification", "no data"),
        "notice": "Area-level indicators provide context only. No landslide, blockage or flood is confirmed.",
        "weather_retrieved_at": weather.get("retrieved_at"),
        "terrain_retrieved_at": (terrain or {}).get("retrieved_at"),
        "downstream_direction": "Unavailable without a hydrological routing model",
    }}}


@app.get("/api/analysis/chain")
async def analytical_chain(cell_id: str):
    screening = await analytical_screening(store)
    cell = next((c for c in screening["cells"] if c["id"] == cell_id), None)
    if not cell:
        raise HTTPException(404, "Unknown screening cell")
    waterways = None
    exposure = None
    if current_osm(store) is True and hasattr(store, "analytical_exposure"):
        result = store.analytical_exposure([cell["geometry"]], 2000, "river", limit=1)
        waterways = result["category_summary"]
        exposure = store.analytical_exposure([cell["geometry"]], 0, limit=1)["category_summary"]
    stages = [
        {"stage": "Rainfall conditions", "status": "model context", "evidence": screening.get("weather")},
        {"stage": "Terrain susceptibility indicators", "status": "derived", "evidence": cell.get("terrain_statistics")},
        {"stage": "Potential slope instability", "status": "hypothesis", "evidence": {"screening_score": cell["screening_score"]}},
        {"stage": "Spatial relationship to waterways", "status": "proximity only", "evidence": waterways, "buffer_m": 2000},
        {"stage": "River obstruction", "status": "hypothesis", "evidence": None},
        {"stage": "Downstream consequences", "status": "unavailable", "evidence": None},
        {"stage": "Infrastructure and settlement effects", "status": "exposure only, effects unverified", "evidence": exposure},
    ]
    return {"data": {"cell_id": cell_id, "stages": stages,
                     "limitations": "No channel blockage, downstream routing, inundation or service disruption has been verified."}}


@app.get("/api/incidents")
def list_incidents() -> dict:
    return {"data": store.incidents(), "meta": {"notice": "Only user submissions are shown in this seed database. They remain UNVERIFIED USER REPORTS until reviewed."}}


@app.post("/api/incidents", status_code=201)
def create_incident(payload: IncidentCreate) -> dict:
    item = store.add_incident({**payload.model_dump(), "source_url": str(payload.source_url) if payload.source_url else None})
    return {"data": item, "notice": "Submission recorded as UNVERIFIED USER REPORT. It is not a confirmed incident."}


@app.get("/api/scenarios")
def list_scenarios() -> dict:
    return {"data": store.scenarios()}


@app.post("/api/scenarios", status_code=201)
async def create_scenario(payload: ScenarioCreate) -> dict:
    cells = await screening_cells(store)
    return {"data": store.add_scenario(payload.name, payload.rainfall_adjustment, calculate_scenario(payload.rainfall_adjustment, cells))}


@app.get("/api/scenarios/{scenario_id}")
def get_scenario(scenario_id: int) -> dict:
    item = store.scenario(scenario_id)
    if not item:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return {"data": item}


@app.post("/api/reports/generate")
async def generate_report() -> dict:
    generated_at = datetime.now(timezone.utc).isoformat()
    area = store.study_areas()[0] if store.study_areas() else {"name": "Study area unavailable", "classification": "unavailable"}
    weather = await get_open_meteo_weather()
    terrain = current_terrain(store)
    selected_cell = next(item for item in hazard_cells() if item["id"] == "HC-002")
    lon, lat = selected_cell["geometry"]["coordinates"]
    nearby = store.assets_within(lon, lat, 2000) if hasattr(store, "assets_within") else None
    summary = exposure_summary(asset_rows=nearby if nearby is not None else store.assets(), cells=await screening_cells(store))
    scenarios = store.scenarios()
    screening = (await hazard_screening())["data"]
    source_lines = [f"- {item['provider']}: {item['status']} ({item['classification']})" for item in store.catalog()]
    weather_section = (
        f"- Provider: {weather['provider']} ({weather['classification']})\n- Retrieved: {weather.get('retrieved_at', 'unavailable')}\n- Previous 24h: {weather.get('rainfall_24h_mm', 'unavailable')} mm\n- Previous 72h: {weather.get('rainfall_72h_mm', 'unavailable')} mm\n- Next 24h: {weather.get('forecast_24h_mm', 'unavailable')} mm"
        if weather["status"] == "connected" else "- No live weather is available; no live measurement is reported."
    )
    terrain_section = f"- Dataset: {terrain['dataset_name']}\n- Mean slope: {terrain['metadata'].get('slope_mean_degrees', 'unavailable')} degrees\n- Coverage: {terrain['metadata'].get('valid_coverage_percent', 'unavailable')}%" if terrain else "- No DEM has been ingested. Terrain values in the bundled screening fixture are illustrative."
    scenario_section = f"- Most recent: {scenarios[0]['name']} ({scenarios[0]['classification']}, rainfall adjustment {scenarios[0]['rainfall_adjustment']}%)." if scenarios else "- No saved scenario is available."
    document = "\n".join([
        "# Himalayan Sentinel — Research Screening Summary", "", f"Generated: {generated_at}",
        "", "## Classification and scope", f"- Study area: {area['name']} ({area['classification']})",
        "- This is an experimental research prototype, not an official warning or emergency decision service.",
        "", "## Data sources", *source_lines,
        "", "## Weather", weather_section,
        "", "## Terrain", terrain_section,
        "", "## Experimental screening", f"- Cells in current response: {len(screening['cells'])}",
        f"- Method: {screening['methodology']}", "- Scores are not calibrated landslide probabilities.",
        "", "## Infrastructure proximity", f"- Assets within selected illustrative 2,000 m buffer: {len(summary['assets'])}.",
        f"- Classification: {summary['classification']}. Proximity is not confirmed damage. {summary['notice']}",
        "", "## Disaster-chain interpretation", "Rainfall, slope screening, a potential landslide pathway, river obstruction, downstream flooding, and infrastructure effects are separate stages. Available links express hypotheses and do not establish that an event occurred.",
        "", "## Scenario", scenario_section,
        "", "## Missing data and limitations", "No calibrated local probability model, validated thresholds, or physical flood simulation is implemented. OSM coverage can be incomplete. User reports remain unverified. Data gaps do not imply absence of hazards or infrastructure.",
        "", "## Methodology", screening["methodology"],
    ])
    return {"data": {"format": "markdown", "document": document, "classification": "deterministic research report; includes provider data only when available", "generated_at": generated_at}}


@app.get("/api/data-sources")
def data_sources() -> dict:
    sources = store.catalog()
    for source in sources:
        if (source["id"] == "osm" and current_osm(store) is False) or (source["id"] == "dem" and store.terrain() and not current_terrain(store)):
            source.update(status="stale boundary", limitation="Reprocess for the current study boundary.")
    return {"data": sources}


@app.get("/api/data-sources/status")
def data_source_status() -> dict:
    return {"data": [{"id": item["id"], "status": item["status"], "classification": item["classification"], "limitation": item["limitation"]} for item in store.catalog()]}

