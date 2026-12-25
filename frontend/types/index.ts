export type PointFeature = { id: string; name: string; category?: string; geometry: { type: string; coordinates: unknown }; classification?: string; [key: string]: unknown };
export type HazardCell = PointFeature & { rainfall_component: number | null; terrain_component: number | null; screening_score: number | null; screening_classification: string; classification: string; method: string; terrain_statistics?: { slope_mean_degrees: number | null; elevation_mean_m?: number | null; valid_pixels: number } };
export type AnalyticalCell = HazardCell & {
  terrain_statistics?: { slope_mean_degrees: number | null; valid_pixels: number; total_pixels?: number; coverage_fraction?: number; elevation_min_m?: number; elevation_max_m?: number };
  explanation: { inputs: { past_72h_mm: number | null; mean_slope_degrees: number | null; slope_coverage_fraction: number | null };
    method: { rainfall_weight: number; terrain_weight: number; moderate_threshold: number; high_threshold: number };
    contributions: { rainfall: number | null; terrain: number | null }; completeness: string;
    provenance: { weather_retrieved_at?: string; terrain_retrieved_at?: string; weather?: string; terrain?: string; forecast_next_24h_mm?: number }; limitations: string[] };
};
export type TerrainLayers = { status: string; preview_corners?: number[][]; previews?: { elevation?: string; slope?: string }; source?: string; retrieved_at?: string };
export type Weather = { status?: string; classification?: string; rainfall_24h_mm: number | null; rainfall_72h_mm: number | null; forecast_24h_mm: number | null; latest_precipitation_mm: number | null; hourly: { time: string; precipitation: number | null }[]; notice: string; provider: string; timestamp: string; units?: string; timezone?: string };

