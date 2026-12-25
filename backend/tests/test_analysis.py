import asyncio
from datetime import datetime, timezone, timedelta

import pytest
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union

from app.analysis import explain, grid_cells, normalize, raster_grid, scenario_cells, validate_method
from app import services


def test_normalization_and_contributions():
    assert normalize(300, 150) == 100
    assert normalize(-1, 150) is None
    assert normalize(float("nan"), 150) is None
    assert normalize(None, 150) is None
    result = explain(75, 30, 1)
    assert result["screening_score"] == 50
    assert result["explanation"]["contributions"] == {"rainfall": 22.5, "terrain": 27.500000000000004}
    assert explain(75, 30, 0.79)["screening_score"] is None
    assert explain(None, 30, 1)["screening_classification"] == "unavailable"
    assert explain(75, 91, 1)["screening_score"] is None


def test_weights_and_thresholds():
    assert explain(150, 0, 1, {"rainfall_weight": 1, "terrain_weight": 0})["screening_score"] == 100
    with pytest.raises(ValueError):
        validate_method({"rainfall_weight": 0.8})
    with pytest.raises(ValueError):
        validate_method({"moderate_threshold": 80})


def test_grid_clips_and_ids_are_stable():
    boundary = mapping(box(77.1, 32.2, 77.2, 32.3))
    cells = grid_cells(boundary)
    assert cells == grid_cells(boundary)
    assert len({c["id"] for c in cells}) == len(cells)
    union = unary_union([shape(c["geometry"]) for c in cells])
    assert union.symmetric_difference(shape(boundary)).area < 1e-7
    with pytest.raises(ValueError):
        grid_cells(boundary, 1)


def test_stale_weather_never_scores(monkeypatch):
    class Storage:
        def study_areas(self): return [{"boundary": mapping(box(77.1, 32.2, 77.2, 32.3))}]
        def terrain(self): return None
    async def stale(*args):
        return {"status": "connected", "rainfall_72h_mm": 150,
                "retrieved_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}
    monkeypatch.setattr(services, "get_open_meteo_weather", stale)
    result = asyncio.run(services.analytical_screening(Storage()))
    assert all(c["screening_score"] is None for c in result["cells"])
    assert not result["cells"][0]["explanation"]["provenance"]["weather_fresh"]


def test_fresh_retrieval_with_stale_model_time_does_not_score(monkeypatch):
    class Storage:
        def study_areas(self): return [{"boundary": mapping(box(77.1, 32.2, 77.2, 32.3))}]
        def terrain(self): return None
    async def stale_model(*args):
        now = datetime.now(timezone.utc)
        return {"status": "connected", "rainfall_72h_mm": 100, "retrieved_at": now.isoformat(),
                "current": {"time": (now - timedelta(days=1)).isoformat()}}
    monkeypatch.setattr(services, "get_open_meteo_weather", stale_model)
    result = asyncio.run(services.analytical_screening(Storage()))
    provenance = result["cells"][0]["explanation"]["provenance"]
    assert provenance["weather_fresh"] and not provenance["model_time_fresh"]
    assert all(c["screening_score"] is None for c in result["cells"])


def test_invalid_inputs_are_serializable_and_never_zero_risk():
    import json
    result = explain(float("nan"), float("inf"), float("nan"))
    assert result["screening_score"] is None
    json.dumps(result, allow_nan=False)


def test_scenario_replays_captured_baseline_without_mutation():
    import copy
    cell = {"id": "one", **explain(75, 30, 1)}
    snapshot = copy.deepcopy([cell])
    first = scenario_cells(snapshot, 50, {"rainfall_weight": 0.5, "terrain_weight": 0.5})
    second = scenario_cells(snapshot, 50, {"rainfall_weight": 0.5, "terrain_weight": 0.5})
    assert first == second
    assert first[0]["baseline_score"] == 50
    assert first[0]["scenario_score"] == 62
    assert snapshot == [cell] and "scenario_score" not in cell


def test_raster_pixel_coverage_and_boundary_cache_invalidation(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from pyproj import Transformer
    from shapely.ops import transform
    forward = Transformer.from_crs(4326, 32643, always_xy=True).transform
    reverse = Transformer.from_crs(32643, 4326, always_xy=True).transform
    x, y = forward(77.19, 32.24)
    x, y = int(x // 30) * 30, int(y // 30) * 30
    meta = {"driver": "GTiff", "height": 20, "width": 20, "count": 1, "dtype": "float32",
            "crs": "EPSG:32643", "transform": from_origin(x, y + 600, 30, 30), "nodata": -9999}
    for name, value in (("elevation", 1200), ("slope", 30)):
        data = np.full((20, 20), value, dtype="float32")
        data[:10, :10] = -9999
        with rasterio.open(tmp_path / f"{name}.tif", "w", **meta) as dst:
            dst.write(data, 1)
    files = {f"{name}_file": str(tmp_path / f"{name}.tif") for name in ("elevation", "slope")}
    boundary = mapping(transform(reverse, box(x + 10, y + 10, x + 590, y + 590)))
    cells = raster_grid(boundary, files)
    stats = [c["terrain_statistics"] for c in cells]
    assert all(s["valid_pixels"] <= s["total_pixels"] for s in stats)
    assert sum(s["valid_pixels"] for s in stats) < sum(s["total_pixels"] for s in stats)
    assert all(s["slope_mean_degrees"] == 30 for s in stats if s["valid_pixels"])
    smaller = mapping(transform(reverse, box(x + 310, y + 310, x + 590, y + 590)))
    assert raster_grid(smaller, files) != cells
    beyond = mapping(transform(reverse, box(x - 300, y - 300, x + 600, y + 600)))
    beyond_stats = [c["terrain_statistics"] for c in raster_grid(beyond, files)]
    assert sum(s["valid_pixels"] for s in beyond_stats) < sum(s["total_pixels"] for s in beyond_stats) * 0.6
