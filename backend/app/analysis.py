"""Deterministic, uncalibrated screening and bounded raster grid summaries."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import shape, box, mapping
from shapely import transform

DEFAULT_METHOD = {"rainfall_weight": 0.45, "terrain_weight": 0.55, "rainfall_scale_mm": 150.0,
                  "slope_scale_degrees": 60.0, "moderate_threshold": 40, "high_threshold": 65}
GRID_METERS = 5000
MIN_COVERAGE = 0.8


def project_geometry(geometry, projector):
    def project(coordinates):
        import numpy as np
        x, y = projector(coordinates[:, 0], coordinates[:, 1])
        return np.column_stack((x, y))
    return transform(geometry, project)


def validate_method(overrides=None):
    method = {**DEFAULT_METHOD, **(overrides or {})}
    if set(method) != set(DEFAULT_METHOD) or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in method.values()):
        raise ValueError("Invalid screening configuration")
    if (min(method["rainfall_weight"], method["terrain_weight"]) < 0 or
        not math.isclose(method["rainfall_weight"] + method["terrain_weight"], 1) or
        min(method["rainfall_scale_mm"], method["slope_scale_degrees"]) <= 0 or
        not 0 < method["moderate_threshold"] < method["high_threshold"] <= 100):
        raise ValueError("Weights must sum to one and thresholds and scales must be valid")
    return method


def normalize(value, scale):
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or not math.isfinite(scale) or scale <= 0:
        return None
    return min(100.0, 100 * value / scale)


def explain(rain, slope, coverage, method=None):
    m = validate_method(method)
    def valid(value, maximum=None):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 and (maximum is None or value <= maximum) else None
    rain, slope, coverage = valid(rain), valid(slope, 90), valid(coverage, 1)
    r = normalize(rain, m["rainfall_scale_mm"])
    t = normalize(slope, m["slope_scale_degrees"]) if coverage is not None and MIN_COVERAGE <= coverage <= 1 and slope is not None and slope <= 90 else None
    rc = r * m["rainfall_weight"] if r is not None else None
    tc = t * m["terrain_weight"] if t is not None else None
    score = round(rc + tc) if rc is not None and tc is not None else None
    category = "unavailable" if score is None else "high" if score >= m["high_threshold"] else "moderate" if score >= m["moderate_threshold"] else "low"
    return {"rainfall_component": r, "terrain_component": t, "screening_score": score,
            "screening_classification": category, "explanation": {
                "inputs": {"past_72h_mm": rain, "mean_slope_degrees": slope, "slope_coverage_fraction": coverage},
                "units": {"past_72h_mm": "mm", "mean_slope_degrees": "degrees", "slope_coverage_fraction": "fraction"},
                "normalization": {"rainfall": "min(100, 100 × mm / rainfall_scale_mm)",
                                  "terrain": "min(100, 100 × degrees / slope_scale_degrees)"},
                "method": m, "contributions": {"rainfall": rc, "terrain": tc},
                "score": score, "category": category,
                "completeness": "complete" if score is not None else "insufficient inputs",
                "limitations": ["Experimental, uncalibrated heuristic; not a landslide probability.",
                                "Rainfall is a shared centroid model product, not a ground observation."]}}


def scenario_cells(baseline_cells, adjustment, method):
    """Recalculate only from the supplied baseline snapshot."""
    if not math.isfinite(adjustment) or not -50 <= adjustment <= 200:
        raise ValueError("Invalid rainfall adjustment")
    cells = []
    for cell in baseline_cells:
        inputs = cell["explanation"]["inputs"]
        rain = inputs["past_72h_mm"]
        adjusted = rain * (1 + adjustment / 100) if rain is not None else None
        result = explain(adjusted, inputs["mean_slope_degrees"], inputs["slope_coverage_fraction"], method)
        cells.append({**cell, "baseline_score": cell["screening_score"], "scenario_score": result["screening_score"],
                      "scenario_classification": result["screening_classification"], "scenario_explanation": result["explanation"]})
    return cells


def grid_cells(boundary, size=GRID_METERS):
    if not isinstance(size, int) or not 1000 <= size <= 20000:
        raise ValueError("Grid size must be between 1000 and 20000 metres")
    forward = Transformer.from_crs(4326, 32643, always_xy=True).transform
    reverse = Transformer.from_crs(32643, 4326, always_xy=True).transform
    from shapely import segmentize
    original = shape(boundary)
    area = project_geometry(segmentize(original, 0.001), forward)
    west, south, east, north = area.bounds
    if (math.ceil(east / size) - math.floor(west / size)) * (math.ceil(north / size) - math.floor(south / size)) > 500:
        raise ValueError("Grid exceeds 500 cells")
    result = []
    for x in range(math.floor(west / size), math.ceil(east / size)):
        for y in range(math.floor(south / size), math.ceil(north / size)):
            clipped = area.intersection(box(x * size, y * size, (x + 1) * size, (y + 1) * size))
            if clipped.is_empty or clipped.area <= 0:
                continue
            # A clipped square can touch a polygon along a line. Keep polygonal area only.
            if clipped.geom_type == "GeometryCollection":
                from shapely.ops import unary_union
                clipped = unary_union([g for g in clipped.geoms if g.geom_type in ("Polygon", "MultiPolygon")])
            wgs = project_geometry(clipped, reverse).intersection(original)
            if wgs.is_empty or wgs.area <= 0:
                continue
            result.append({"id": f"G{size}-{x}-{y}", "name": f"Grid {x}, {y}",
                           "geometry": mapping(wgs)})
    return result


@lru_cache(maxsize=8)
def _raster_grid(boundary_json, size, elevation_path, slope_path, signatures):
    import json
    import numpy as np
    import rasterio
    from rasterio.features import geometry_mask, geometry_window
    boundary = json.loads(boundary_json)
    forward = Transformer.from_crs(4326, 32643, always_xy=True).transform
    cells = grid_cells(boundary, size)
    with rasterio.open(elevation_path) as elevation, rasterio.open(slope_path) as slope:
        if elevation.crs.to_epsg() != 32643 or slope.crs.to_epsg() != 32643 or elevation.transform != slope.transform:
            raise ValueError("Processed rasters must share an EPSG:32643 pixel grid")
        for cell in cells:
            polygon = mapping(project_geometry(shape(cell["geometry"]), forward))
            try:
                # Include expected pixel centres beyond the raster footprint in coverage.
                window = geometry_window(slope, [polygon], boundless=True)
                s = slope.read(1, window=window, boundless=True, masked=True).astype("float64")
                e = elevation.read(1, window=window, boundless=True, masked=True).astype("float64")
                inside = ~geometry_mask([polygon], out_shape=s.shape, transform=slope.window_transform(window))
                valid_s = inside & ~np.ma.getmaskarray(s) & np.isfinite(s.filled(np.nan))
                valid_e = inside & ~np.ma.getmaskarray(e) & np.isfinite(e.filled(np.nan))
                count = int(inside.sum())
                sv, ev = s.data[valid_s], e.data[valid_e]
                cell["terrain_statistics"] = {"total_pixels": count, "valid_pixels": int(sv.size),
                    "coverage_fraction": float(sv.size / count) if count else 0,
                    "slope_mean_degrees": round(float(sv.mean()), 2) if sv.size else None,
                    "elevation_min_m": round(float(ev.min()), 2) if ev.size else None,
                    "elevation_max_m": round(float(ev.max()), 2) if ev.size else None}
            except ValueError:
                cell["terrain_statistics"] = {"total_pixels": 0, "valid_pixels": 0, "coverage_fraction": 0,
                    "slope_mean_degrees": None}
    return cells


def raster_grid(boundary, metadata, size=GRID_METERS):
    import json
    paths = [str(Path(metadata[key]).resolve()) for key in ("elevation_file", "slope_file")]
    signatures = tuple((Path(p).stat().st_mtime_ns, Path(p).stat().st_size) for p in paths)
    import copy
    return copy.deepcopy(_raster_grid(json.dumps(boundary, sort_keys=True), size, *paths, signatures))
