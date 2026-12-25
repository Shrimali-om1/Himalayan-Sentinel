"""Controlled DEM inspection and slope derivation for a manually supplied GeoTIFF."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from pyproj import CRS, Transformer
from rasterio.features import geometry_mask, geometry_window
from rasterio.transform import array_bounds
from rasterio.warp import calculate_default_transform, reproject, Resampling
from shapely.geometry import shape, box, mapping
from shapely.ops import transform as transform_geometry

MAX_PIXELS = 8_000_000


def cell_statistics(elevation_path: str, slope_path: str, cells: list[dict]) -> dict:
    """Summarize valid pixels within 250 m of each illustrative screening point."""
    from rasterio.mask import mask
    from shapely.geometry import Point
    project = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform
    result = {}
    with rasterio.open(elevation_path) as elevation, rasterio.open(slope_path) as slope:
        for cell in cells:
            lon, lat = cell["geometry"]["coordinates"]
            x, y = project(lon, lat)
            footprint = mapping(Point(x, y).buffer(250))
            try:
                elev, _ = mask(elevation, [footprint], crop=True, filled=False)
                slp, _ = mask(slope, [footprint], crop=True, filled=False)
                e, s = elev[0].compressed(), slp[0].compressed()
                result[cell["id"]] = {"radius_m": 250, "valid_pixels": int(s.size), "elevation_mean_m": round(float(e.mean()), 2) if e.size else None, "slope_mean_degrees": round(float(s.mean()), 2) if s.size else None}
            except ValueError:
                result[cell["id"]] = {"radius_m": 250, "valid_pixels": 0, "elevation_mean_m": None, "slope_mean_degrees": None}
    return result


def process_dem(path: str | Path, boundary_geojson: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    if not source.is_file() or source.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("Provide an existing .tif or .tiff DEM file.")
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    slope_path = output / f"{source.stem}_slope_utm43n.tif"
    area_wgs84 = shape(boundary_geojson)
    if area_wgs84.is_empty or not area_wgs84.is_valid or area_wgs84.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Study area boundary is invalid GeoJSON.")
    try:
        opened = rasterio.open(source)
    except rasterio.errors.RasterioError as exc:
        raise ValueError(f"Could not read DEM GeoTIFF: {exc}") from exc
    with opened as dataset:
        if dataset.crs is None:
            raise ValueError("DEM has no CRS; assign a CRS before processing.")
        if dataset.count < 1:
            raise ValueError("DEM does not contain a readable band.")
        src_crs = CRS.from_user_input(dataset.crs)
        to_source = Transformer.from_crs("EPSG:4326", src_crs, always_xy=True).transform
        area_in_source = transform_geometry(to_source, area_wgs84)
        if not box(*dataset.bounds).intersects(area_in_source):
            raise ValueError("DEM extent does not overlap the configured study area.")
        if not box(*dataset.bounds).covers(area_in_source):
            raise ValueError("DEM does not cover the full study boundary. Mosaic the required tiles before processing.")
        src_meta = dataset.meta.copy()
        window = geometry_window(dataset, [mapping(area_in_source)])
        if window.width * window.height > MAX_PIXELS:
            raise ValueError(f"The study-area DEM window exceeds the {MAX_PIXELS:,}-pixel processing limit.")
        raw = dataset.read(1, window=window, masked=True).astype("float64")
        src_meta["transform"] = rasterio.windows.transform(window, dataset.transform)
        src_meta["width"], src_meta["height"] = int(window.width), int(window.height)
        source_resolution = [abs(float(dataset.res[0])), abs(float(dataset.res[1]))]
        source_nodata = dataset.nodata
        elevation_units = dataset.units[0] if dataset.units else None
        source_bounds = [float(v) for v in array_bounds(src_meta["height"], src_meta["width"], src_meta["transform"])]

    # UTM zone 43N is a local metric CRS appropriate for this pilot region.
    dst_crs = CRS.from_epsg(32643)
    area_to_metric = Transformer.from_crs("EPSG:4326", dst_crs, always_xy=True).transform
    area_metric = transform_geometry(area_to_metric, area_wgs84)
    transform, width, height = calculate_default_transform(src_crs, dst_crs, src_meta["width"], src_meta["height"], *source_bounds)
    if width * height > MAX_PIXELS:
        raise ValueError(f"Reprojected DEM exceeds the {MAX_PIXELS:,}-pixel processing limit.")
    destination = np.full((height, width), np.nan, dtype="float32")
    reproject(source=raw.filled(np.nan).astype("float32"), destination=destination, src_transform=src_meta["transform"],
              src_crs=src_crs, src_nodata=np.nan, dst_transform=transform, dst_crs=dst_crs, dst_nodata=np.nan,
              resampling=Resampling.bilinear)
    inside_area = geometry_mask([mapping(area_metric)], out_shape=destination.shape, transform=transform, invert=True)
    valid = np.isfinite(destination) & inside_area
    if not valid.any():
        raise ValueError("The overlapping study area contains no valid elevation pixels.")

    # np.gradient returns dz/dy, dz/dx; UTM resolutions make these derivatives metric.
    yres, xres = abs(float(transform.e)), abs(float(transform.a))
    filled = np.where(valid, destination, np.nanmedian(destination[valid]))
    dz_dy, dz_dx = np.gradient(filled, yres, xres)
    slope_degrees = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy))).astype("float32")
    slope_valid = valid.copy()
    slope_valid[1:-1, :] &= valid[:-2, :] & valid[2:, :]
    slope_valid[:, 1:-1] &= valid[:, :-2] & valid[:, 2:]
    slope_degrees[~slope_valid] = np.nan
    if not slope_valid.any():
        raise ValueError("No valid slope pixels remain after NoData masking.")
    values, slope_values = destination[valid], slope_degrees[slope_valid]
    profile = {"driver": "GTiff", "height": height, "width": width, "count": 1, "dtype": "float32", "crs": dst_crs,
               "transform": transform, "nodata": -9999.0, "compress": "deflate"}
    with rasterio.open(slope_path, "w", **profile) as output_dataset:
        output_dataset.write(np.where(slope_valid, slope_degrees, -9999.0), 1)
        output_dataset.set_band_description(1, "slope_degrees")

    elevation_path = output / f"{source.stem}_elevation_utm43n.tif"
    with rasterio.open(elevation_path, "w", **profile) as output_dataset:
        output_dataset.write(np.where(valid, destination, -9999.0), 1)
        output_dataset.set_band_description(1, "elevation_m")

    # MapLibre image sources use four WGS84 corners. Reproject previews to a north-up WGS84 grid.
    preview_transform, pw, ph = calculate_default_transform(dst_crs, "EPSG:4326", width, height, *array_bounds(height, width, transform))
    scale = max(pw / 768, ph / 768, 1)
    pw, ph = max(1, round(pw / scale)), max(1, round(ph / scale))
    preview_transform = preview_transform * rasterio.Affine.scale(scale, scale)
    previews = {}
    for label, values_array, mask, low, high in [("elevation", destination, valid, float(values.min()), float(values.max())), ("slope", slope_degrees, slope_valid, 0.0, 60.0)]:
        preview = np.full((ph, pw), np.nan, dtype="float32")
        reproject(np.where(mask, values_array, np.nan).astype("float32"), preview, src_transform=transform, src_crs=dst_crs, src_nodata=np.nan,
                  dst_transform=preview_transform, dst_crs="EPSG:4326", dst_nodata=np.nan, resampling=Resampling.nearest)
        good = np.isfinite(preview)
        fraction = np.clip((np.nan_to_num(preview, nan=low) - low) / max(high - low, 1e-6), 0, 1)
        stops = np.array([[40, 85, 145], [80, 170, 130], [237, 201, 102], [176, 76, 55]]) if label == "elevation" else np.array([[55, 145, 100], [225, 198, 92], [225, 123, 62], [155, 44, 50]])
        rgb = np.stack([np.interp(fraction, np.linspace(0, 1, 4), stops[:, i]) for i in range(3)], axis=-1).astype("uint8")
        rgba = np.dstack((rgb, np.where(good, 190, 0).astype("uint8")))
        image_path = output / f"{source.stem}_{label}_preview.png"
        Image.fromarray(rgba).save(image_path)
        previews[label] = str(image_path)
    left, bottom, right, top = array_bounds(ph, pw, preview_transform)

    return {
        "dataset_name": source.name, "source": "manually supplied GeoTIFF; source/license must be recorded by operator",
        "source_file": str(source), "slope_file": str(slope_path), "source_crs": src_crs.to_string(),
        "elevation_file": str(elevation_path), "previews": previews,
        "preview_corners": [[left, top], [right, top], [right, bottom], [left, bottom]],
        "analysis_crs": dst_crs.to_string(), "source_resolution": source_resolution,
        "analysis_resolution_m": [abs(float(transform.a)), abs(float(transform.e))],
        "elevation_units": elevation_units or "source units unspecified", "source_nodata": source_nodata,
        "valid_pixels": int(valid.sum()), "total_pixels": int(inside_area.sum()),
        "valid_coverage_percent": round(float(valid.sum() / max(inside_area.sum(), 1) * 100), 2),
        "slope_valid_pixels": int(slope_valid.sum()),
        "elevation_min": round(float(values.min()), 2), "elevation_max": round(float(values.max()), 2),
        "elevation_mean": round(float(values.mean()), 2), "slope_min_degrees": round(float(slope_values.min()), 2),
        "slope_max_degrees": round(float(slope_values.max()), 2), "slope_mean_degrees": round(float(slope_values.mean()), 2),
        "coverage": "Raster footprint overlap checked; elevation and slope summaries are clipped to the configured study-area polygon.",
        "method": "Bilinear reprojection to WGS 84 / UTM zone 43N; slope = atan(sqrt((dz/dx)^2 + (dz/dy)^2)) in degrees using pixel gradients. NoData cells are omitted from summaries.",
    }

