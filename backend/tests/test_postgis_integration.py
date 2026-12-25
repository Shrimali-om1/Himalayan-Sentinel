"""Real PostGIS tests. Set POSTGIS_TEST_DATABASE_URL to opt into an isolated schema.

The role needs CREATE on the test database. The PostGIS extension must exist in public.
Only the uniquely named schema created by this fixture is removed.
"""
import os
from uuid import uuid4

import pytest
import psycopg
from psycopg import sql
from fastapi.testclient import TestClient

from app import main
from app.storage import PostgresStore


@pytest.fixture
def postgis_store():
    dsn = os.getenv("POSTGIS_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set POSTGIS_TEST_DATABASE_URL to run real PostGIS integration tests")
    schema = "sentinel_test_" + uuid4().hex
    admin = PostgresStore(dsn)
    with admin.connection() as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        store = PostgresStore(dsn, options=f"-c search_path={schema},public")
        store.initialize()
        yield store, schema
    finally:
        with admin.connection() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_migration_geometry_constraints_and_role(postgis_store):
    store, schema = postgis_store
    store.initialize()
    with store.connection() as conn:
        identity = conn.execute("SELECT current_user AS name, rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()
        assert identity["name"] and not identity["rolsuper"]
        assert conn.execute("SELECT has_schema_privilege(current_user, %s, 'CREATE') AS allowed", (schema,)).fetchone()["allowed"]
        assert conn.execute("SELECT PostGIS_Lib_Version() AS v").fetchone()["v"]
        columns = conn.execute("SELECT f_table_name, f_geometry_column, srid FROM geometry_columns WHERE f_table_schema=%s", (schema,)).fetchall()
        assert {("study_areas", "boundary", 4326), ("infrastructure_assets", "asset_geometry", 4326), ("incidents", "location", 4326)} <= {(r["f_table_name"], r["f_geometry_column"], r["srid"]) for r in columns}
        indexes = conn.execute("SELECT indexname FROM pg_indexes WHERE schemaname=%s", (schema,)).fetchall()
        assert {"study_areas_boundary_gix", "infrastructure_assets_geography_gix", "incidents_location_gix"} <= {r["indexname"] for r in indexes}
        constraints = conn.execute("SELECT contype FROM pg_constraint WHERE connamespace=%s::regnamespace", (schema,)).fetchall()
        assert {"p", "u", "f"} <= {r["contype"] for r in constraints}
    assert store.health()["status"] == "connected"
    assert store.health()["postgis"] != "unavailable"
    assert store.study_area("kullu-manali-demo")["classification"] == "illustrative"


def test_persistence_across_store_and_app_restart(postgis_store, monkeypatch):
    store, schema = postgis_store
    monkeypatch.setattr(main, "store", store)
    boundary = {"type": "Polygon", "coordinates": [[[77.1,32.2],[77.2,32.2],[77.2,32.3],[77.1,32.3],[77.1,32.2]]]}
    with TestClient(main.app) as client:
        assert client.get("/api/health").json()["database"]["driver"] == "postgresql"
        assert client.put("/api/study-areas/configure", json={"name":"Integration area", "description":"Synthetic test boundary", "boundary":boundary}).status_code == 200
        scenario = client.post("/api/scenarios", json={"name":"Integration scenario", "rainfall_adjustment":25}).json()["data"]
        incident = client.post("/api/incidents", json={"incident_type":"landslide", "description":"Synthetic integration test report", "latitude":32.24, "longitude":77.19}).json()["data"]
        assert scenario["classification"] == "SIMULATED SCENARIO"
        assert incident["verification_status"] == "UNVERIFIED USER REPORT"
    reopened = PostgresStore(store.dsn, options=f"-c search_path={schema},public")
    monkeypatch.setattr(main, "store", reopened)
    with TestClient(main.app) as client:
        assert client.get("/api/study-areas").json()["data"][0]["name"] == "Integration area"
        assert client.get(f"/api/scenarios/{scenario['id']}").json()["data"]["name"] == "Integration scenario"
        assert any(row["id"] == incident["id"] for row in client.get("/api/incidents").json()["data"])


def test_spatial_queries_and_idempotent_ingestion(postgis_store):
    store, _ = postgis_store
    # Synthetic records exercise the ingestion path only inside the isolated test schema.
    assets = [{"id":"node/900001", "source_id":"node/900001", "category":"healthcare", "name":"Synthetic clinic", "geometry":{"type":"Point", "coordinates":[77.174,32.256]}, "source":"Synthetic test fixture", "classification":"illustrative", "retrieved_at":"2026-01-01T00:00:00Z", "attributes":{}}]
    for _ in range(2):
        store.record_osm_ingestion(assets, "synthetic test fixture")
    with store.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM infrastructure_assets WHERE id='node/900001'").fetchone()["n"] == 1
        spatial = conn.execute("SELECT ST_Distance(ST_SetSRID(ST_MakePoint(77.174,32.256),4326)::geography,ST_SetSRID(ST_MakePoint(77.175,32.256),4326)::geography) AS meters, ST_Intersects(boundary,ST_SetSRID(ST_MakePoint(77.174,32.256),4326)) AS intersects FROM study_areas WHERE id='kullu-manali-demo'").fetchone()
        assert 90 < spatial["meters"] < 100
        assert spatial["intersects"]
    nearby = store.assets_within(77.174, 32.256, 100, "healthcare")
    assert len(nearby) == 1 and nearby[0]["distance_meters"] == 0
    assert nearby[0]["intersects_buffer"]
    assert nearby[0]["classification"] == "illustrative"
    assert store.assets_within(77.18, 32.256, 100, "healthcare") == []
    assert store.assets()[0]["classification"] == "illustrative"


def test_weather_upsert_and_source_persistence(postgis_store):
    store, _ = postgis_store
    weather = {"provider":"Synthetic test fixture", "source_url":"https://example.test/weather",
               "retrieved_at":"2026-01-01T00:00:00Z", "timezone":"UTC", "units":"mm",
               "classification":"forecast/model product", "location":{"latitude":32.24,"longitude":77.19},
               "hourly":[{"time":"2026-01-01T01:00","precipitation_mm":2.5}]}
    store.record_weather(weather)
    store.record_weather(weather)
    with store.connection() as conn:
        row = conn.execute("SELECT count(*) AS n, ST_SRID(location) AS srid FROM weather_records GROUP BY ST_SRID(location)").fetchone()
        assert row == {"n":1, "srid":4326}
    assert store.source("open-meteo")["classification"] == "forecast/model product"


def test_health_reports_connection_failure(postgis_store, monkeypatch):
    store, _ = postgis_store
    def unavailable():
        raise psycopg.OperationalError("simulated connection failure")
    monkeypatch.setattr(store, "connection", unavailable)
    monkeypatch.setattr(main, "store", store)
    # Exercise health without starting a new lifespan, which correctly requires a database.
    response = main.health()
    assert response.status_code == 503
    assert response.body and b'"status":"unavailable"' in response.body


def test_osm_snapshot_preserves_previous_records_without_exposing_them(postgis_store):
    store, _ = postgis_store
    def fixture(identifier):
        return {"id": identifier, "source_id": identifier, "category": "school", "name": "Synthetic fixture",
                "geometry": {"type": "Point", "coordinates": [77.174, 32.256]},
                "source": "Synthetic test fixture", "classification": "illustrative",
                "retrieved_at": "2026-01-01T00:00:00Z", "attributes": {}}
    store.record_osm_ingestion([fixture("node/900001"), fixture("node/900002")], "synthetic fixture")
    store.record_osm_ingestion([fixture("node/900002")], "synthetic fixture")
    assert [a["id"] for a in store.assets()] == ["node/900002"]
    assert len(store.assets_within(77.174, 32.256, 100)) == 1
    with store.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM infrastructure_assets WHERE source_id='osm'").fetchone()["n"] == 2


def test_analytical_union_buffers_and_clipped_road_length(postgis_store):
    store, _ = postgis_store
    def asset(identifier, category, geometry):
        return {"id": identifier, "source_id": identifier, "category": category, "name": identifier,
                "geometry": geometry, "source": "Synthetic test fixture", "classification": "real provider data",
                "retrieved_at": "2026-01-01T00:00:00Z", "attributes": {}}
    store.record_osm_ingestion([
        asset("way/900010", "road", {"type": "LineString", "coordinates": [[77.17,32.25],[77.19,32.25]]}),
        asset("node/900011", "healthcare", {"type": "Point", "coordinates": [77.18,32.25]}),
        asset("node/900012", "school", {"type": "Point", "coordinates": [77.18,32.255]}),
    ], "synthetic test fixture")
    a = {"type":"Polygon", "coordinates":[[[77.175,32.248],[77.181,32.248],[77.181,32.252],[77.175,32.252],[77.175,32.248]]]}
    b = {"type":"Polygon", "coordinates":[[[77.179,32.248],[77.185,32.248],[77.185,32.252],[77.179,32.252],[77.179,32.248]]]}
    intersection = store.analytical_exposure([a,b], 0)
    assert intersection["total"] == 2
    road = next(r for r in intersection["category_summary"] if r["category"] == "road")
    assert road["count"] == 1 and 900 < road["road_length_m"] < 1000
    nearby = store.analytical_exposure([a,b], 500, limit=1)
    assert nearby["total"] == 3 and len(nearby["assets"]) == 1
    assert store.analytical_exposure([a,b], 500, "school")["total"] == 1


def test_analytical_scenario_snapshot_replays_after_reopen(postgis_store, monkeypatch):
    from app.analysis import explain
    store, schema = postgis_store
    cell = {"id": "test-grid", "geometry": {"type": "Polygon", "coordinates": [
        [[77.17,32.24],[77.19,32.24],[77.19,32.26],[77.17,32.26],[77.17,32.24]]]}, **explain(75, 30, 1)}
    store.record_osm_ingestion([{"id": "node/900099", "source_id": "node/900099", "category": "school",
        "name": "Synthetic school", "geometry": {"type": "Point", "coordinates": [77.18,32.25]},
        "source": "Synthetic test fixture", "classification": "real provider data",
        "retrieved_at": "2026-01-01T00:00:00Z", "attributes": {}}], "synthetic test fixture")
    async def baseline(*args, **kwargs):
        return {"cells": [cell], "boundary_fingerprint": "synthetic", "grid_meters": 5000}
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "analytical_screening", baseline)
    monkeypatch.setattr(main, "current_real_osm", lambda _: True)
    with TestClient(main.app) as client:
        response = client.post("/api/analysis/scenarios", json={"name": "Synthetic replay test", "rainfall_adjustment": 200})
        assert response.status_code == 201
        saved = response.json()["data"]
        assert saved["classification"] == "SIMULATED SCENARIO"
        assert saved["results"]["exposure_high_cells"]["baseline"] == []
        assert saved["results"]["exposure_high_cells"]["scenario"][0]["count"] == 1
    reopened = PostgresStore(store.dsn, options=f"-c search_path={schema},public")
    monkeypatch.setattr(main, "store", reopened)
    with TestClient(main.app) as client:
        replay = client.get(f"/api/analysis/scenarios/{saved['id']}/replay").json()["data"]
        assert replay["matches_saved_scores"]
        assert replay["cells"][0]["baseline_score"] == 50
