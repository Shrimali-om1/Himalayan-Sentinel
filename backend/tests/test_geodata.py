import json

import pytest
from shapely.geometry import box, Point, LineString

from app.geodata import boundary_fingerprint, category_for, normalized_feature, read_geojson
from app import services


def test_categories_and_clipped_geometry():
    boundary = box(77.1, 32.2, 77.2, 32.3)
    assert category_for({"waterway":"river"}) == "river"
    assert category_for({"highway":"primary", "bridge":"yes"}) == "bridge"
    assert category_for({"place":"village"}) == "settlement"
    record = normalized_feature("way/1", {"highway":"primary"}, LineString([(77.0,32.25),(77.15,32.25)]), boundary, "test", "2026-01-01")
    assert record["geometry"]["coordinates"][0][0] == pytest.approx(77.1)
    assert normalized_feature("node/1", {"amenity":"school"}, Point(76,32), boundary, "test", "2026-01-01") is None


def test_geojson_requires_original_ids_and_deduplicates(tmp_path):
    feature = {"type":"Feature", "id":"node/7", "properties":{"tags":{"amenity":"school"}}, "geometry":{"type":"Point", "coordinates":[77.15,32.25]}}
    file = tmp_path / "features.geojson"
    file.write_text(json.dumps({"type":"FeatureCollection", "features":[feature,feature]}))
    assert len(read_geojson(file, box(77.1,32.2,77.2,32.3), "test", "2026-01-01")) == 1
    feature["id"] = "invented"
    file.write_text(json.dumps({"type":"FeatureCollection", "features":[feature]}))
    with pytest.raises(ValueError, match="original OSM id"):
        read_geojson(file, box(77.1,32.2,77.2,32.3), "test", "2026-01-01")


def test_missing_components_do_not_produce_scores():
    assert services.calculate_screening_score(None, 50) is None
    assert services.calculate_screening_score(50, None) is None


def test_boundary_identity_and_stale_terrain(tmp_path):
    boundary = {"type": "Polygon", "coordinates": [[[77.1,32.2],[77.2,32.2],[77.2,32.3],[77.1,32.2]]]}
    original = boundary_fingerprint(boundary)
    artifact = tmp_path / "terrain.tif"
    artifact.touch()
    class Storage:
        def terrain(self):
            return {"metadata": {"boundary_fingerprint": original, "elevation_file": str(artifact), "slope_file": str(artifact)}}
        def study_areas(self):
            return [{"boundary": boundary}]
    storage = Storage()
    assert services.current_terrain(storage)
    artifact.unlink()
    assert services.current_terrain(storage) is None
    artifact.touch()
    boundary["coordinates"][0][1][0] = 77.3
    assert services.current_terrain(storage) is None


def test_geojson_rejects_projected_coordinates(tmp_path):
    file = tmp_path / "projected.geojson"
    file.write_text(json.dumps({"type":"FeatureCollection","features":[{"type":"Feature","id":"node/7",
        "properties":{"amenity":"school"},"geometry":{"type":"Point","coordinates":[500000,3500000]}}]}))
    with pytest.raises(ValueError, match="WGS84"):
        read_geojson(file, box(77.1,32.2,77.2,32.3), "test", "2026-01-01")


def test_overpass_multipolygon_and_waterway():
    from app.osm import parse_overpass_elements
    ring = [{"lon":77.1,"lat":32.2},{"lon":77.2,"lat":32.2},{"lon":77.2,"lat":32.3},{"lon":77.1,"lat":32.2}]
    result = parse_overpass_elements({"elements":[
        {"type":"relation","id":1,"tags":{"type":"multipolygon","building":"yes"},"members":[{"role":"outer","geometry":ring}]},
        {"type":"way","id":2,"tags":{"waterway":"river"},"geometry":ring[:2]}]}, "2026-01-01")
    assert [(r["category"], r["geometry"]["type"]) for r in result] == [("building","Polygon"),("river","LineString")]
