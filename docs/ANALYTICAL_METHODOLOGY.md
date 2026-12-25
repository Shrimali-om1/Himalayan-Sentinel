# Phase 4 analytical methodology

## Scope

This is engineering screening for research. Scores and cutoffs are uncalibrated, and have no interpretation as probabilities or warnings. No slope failure, blockage, flood extent or service disruption is confirmed by this analysis.

## Screening

The previous interface used four illustrative points, with 250 m DEM neighbourhoods when available. The analytical endpoints now use a fixed-origin WGS 84 / UTM 43N grid clipped to the active boundary. The default is 5,000 m, giving a manageable number of cells across the pilot area. Set `ANALYSIS_GRID_METERS` in the process environment or pass `grid_meters` to the screening endpoint. Sizes from 1,000 to 20,000 m are supported, with a 500-cell bounding-box limit. Smaller cells increase processing and display cost and do not improve model resolution. IDs contain grid size and projected grid coordinates.

The processed DEM and slope rasters supply pixel-centre statistics within each clipped cell. Valid slope pixels divided by expected pixel centres gives coverage. Cells with less than 80% coverage have no score. Elevation range is reported as context. Slope represents steepness and is not evidence of failure. The DEM is reprojected to UTM 43N during ingestion and slope is calculated from metric elevation gradients. Raster summaries are cached by boundary, grid size, file paths, modification times and sizes.

The Open-Meteo past 72-hour precipitation total in mm is shared across cells at the study centroid. It is model output, not a ground measurement. Previous 24h and next 24h totals provide context; the forecast is excluded from the score. Missing hourly windows, retrievals older than six hours or provider current timestamps older than six hours produce no score. The provider current timestamp does not establish the model initialization time.

For valid inputs, let R = min(100, 100 × rain_mm / 150) and T = min(100, 100 × mean_slope_degrees / 60). Score = round(0.45 R + 0.55 T). Low is below 40, moderate is 40–64, and high is 65 or above. These scales, weights and thresholds retain the previous heuristic for continuity. They are illustrative assumptions without local calibration. The two components represent rainfall loading and terrain steepness without adding correlated rainfall or slope indicators. Coverage describes input completeness and has no predictive-confidence interpretation.

## Exposure and pathways

PostGIS unions selected cell polygons before querying current OSM features with geography distance in metres. A feature is counted once by its stored ID. Intersections use geometry predicates; intersecting road length uses geography length of the clipped line. OSM road features are segments, not distinct physical roads. Buffers indicate proximity only. OSM completeness varies, and the inventory does not include population or service status.

The chain separates model context, derived terrain, hypothesized instability and river obstruction, and unverified consequences. River proximity alone cannot establish blockage. Downstream routing and hydraulic modelling are unavailable.

## Scenarios

The rainfall adjustment multiplies the baseline 72h model total by 1 + adjustment/100. Terrain stays fixed. Scenario weights and thresholds can be configured through the analytical scenario API. Saved results include input indicators, baseline scores, configuration, timestamps and boundary identity. High-cell exposure uses the same union-based intersection method. Scenarios are hypothetical sensitivities, not forecasts or simulations of physical events.

## Reproduction and limitations

Use `GET /api/analysis/screening` to inspect inputs and explanations, `GET /api/analysis/exposure?cell_ids=...&buffer_meters=2000` for exposure, and `POST /api/analysis/scenarios` with name, rainfall_adjustment and optional rainfall_weight, thresholds and grid_meters for a saved scenario. The screening endpoint also accepts rainfall_weight, moderate_threshold, high_threshold, rainfall_scale_mm and slope_scale_degrees. Pass grid_meters to exposure when using a nondefault grid. Use `GET /api/analysis/scenarios/{id}/replay` to verify scores from the saved inputs. A fresh provider request can differ. Exposure summaries are stored with the scenario, but replay does not requery the historical inventory. Changing the active boundary invalidates mismatched terrain and OSM snapshots.

Tests verify calculation, geometry and database behavior. Scientific validation would require independent event inventories, local observations and evaluation against held-out events. No such validation is claimed. The centroid weather sample cannot resolve local rainfall variation. Grid clipping, raster resolution and OSM mapping affect results.

## Pilot verification example

In the December 25, 2026 verification run, the centroid model supplied 27.4 mm over the previous 72h. The 5 km grid produced 12 cells, with 11 low and one moderate score. Cell G5000-139-714 had mean slope 35.4° and score 41. A hypothetical 200% rainfall increase gave score 58 and moved all 12 cells into the moderate category. These are heuristic results for that input snapshot.

The first two cells with a 2,000 m buffer matched 127 unique OSM features, including 24 road features, 2 bridges and 101 waterways. Seven road features intersected the cells, with approximately 9,784 m of clipped road geometry. The measured screening request took about 2.7 seconds including a provider request, and the two-cell database query took about 0.16 seconds on the development machine. Timings and weather may vary.

A separate read-only sensitivity check used a 200% rainfall adjustment and a hypothetical high threshold of 50. Ten cells were high and two moderate. The union of high cells intersected 2,653 unique OSM features, including 806 road features with about 301 km of clipped geometry. This check did not save a scenario or alter the inventory.

Provider reference [Open-Meteo documentation](https://open-meteo.com/en/docs). Multiple coordinates are supported, but model grids vary and requests consume provider capacity. This phase retains one cached centroid request per 15 minutes to avoid implying fine-scale observations. See [provider terms](https://open-meteo.com/en/terms) for usage limits.
