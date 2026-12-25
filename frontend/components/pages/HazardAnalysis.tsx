"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shared/PageHeader";
import { SentinelMap } from "@/components/maps/SentinelMap";
import { api } from "@/lib/api";
import type { AnalyticalCell, TerrainLayers } from "@/types";

type Analysis = { cells: AnalyticalCell[]; grid_meters: number; status: string; notice: string };
type Area = { name: string; boundary: { type: string; coordinates: unknown } };
const NO_ASSETS: never[] = [];
const fmt = (v: number | null | undefined, unit = "") => v == null ? "Unavailable" : `${v.toFixed(1)}${unit}`;

export function HazardAnalysis() {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [area, setArea] = useState<Area | null>(null);
  const [terrain, setTerrain] = useState<TerrainLayers | null>(null);
  const [selected, setSelected] = useState("");
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([api<{data: Analysis}>("/analysis/screening"), api<{data: Area[]}>("/study-areas"), api<{data: TerrainLayers}>("/terrain/status")])
      .then(([a, b, t]) => { if (active) { setAnalysis(a.data); setArea(b.data[0]); setTerrain(t.data); setSelected(a.data.cells[0]?.id ?? ""); } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, []);
  const visible = analysis?.cells.filter(c => filter === "all" || c.screening_classification === filter) ?? [];
  const cell = visible.find(c => c.id === selected) ?? visible[0];
  const e = cell?.explanation;
  return <>
    <PageHeader status="research prototype" notice="Experimental analysis. Review source provenance and limitations before interpreting results." eyebrow="Experimental screening" title="Hazard Analysis" description="Inspect model rainfall, local terrain and the calculation behind each screening cell."/>
    {error && <p className="error">{error}</p>}
    {!analysis && !error && <p>Loading screening cells…</p>}
    {analysis && <>
      <section className="card"><h2>Methodology and guardrails</h2><p className="method">Score = 0.45 × rainfall component + 0.55 × terrain component. Components scale previous 72h model rainfall to 150 mm and mean slope to 60°, capped at 100. Thresholds are uncalibrated. This is not a landslide probability or warning.</p>
      <p>Grid size {analysis.grid_meters.toLocaleString()} m · {analysis.status}. Rainfall is shared at the study centroid. At least 80% slope pixel coverage is required.</p></section>
      <section className="card section-space"><h2>Screening cells</h2>
      <label>Classification filter <select value={filter} onChange={e => setFilter(e.target.value)}>{["all","high","moderate","low","unavailable"].map(v => <option key={v}>{v}</option>)}</select></label>
      <p className="small">Legend · low &lt;40 · moderate 40–64 · high ≥65 · unavailable has insufficient inputs. Map colour follows score from green to red, with grey for unavailable cells.</p>
      <div className="grid two"><SentinelMap hazards={visible} assets={NO_ASSETS} boundary={area?.boundary} terrain={terrain} onSelect={item => { if (item.id) setSelected(item.id); }}/>
      <div><label>Selected cell <select value={cell?.id ?? ""} onChange={e => setSelected(e.target.value)}>{visible.map(c => <option key={c.id} value={c.id}>{c.id}</option>)}</select></label>
      {!cell && <p>No cells match this filter.</p>}
      {cell && e && <article className="card section-space"><h3>{cell.id} · {cell.screening_classification}</h3>
        <div className="metric-value">{cell.screening_score ?? "Unavailable"}</div>
        <p>Previous 72h model rainfall · {fmt(e.inputs.past_72h_mm, " mm")}</p>
        <p>Next 24h forecast · {fmt(e.provenance.forecast_next_24h_mm, " mm")} · context only</p>
        <p>Mean slope · {fmt(e.inputs.mean_slope_degrees, "°")}</p>
        <p>Valid slope coverage · {e.inputs.slope_coverage_fraction == null ? "Unavailable" : fmt(e.inputs.slope_coverage_fraction * 100, "%")} · {cell.terrain_statistics?.valid_pixels ?? 0} pixels</p>
        <p>Rainfall component {fmt(cell.rainfall_component)} × {e.method.rainfall_weight} = {fmt(e.contributions.rainfall)}</p>
        <p>Terrain component {fmt(cell.terrain_component)} × {e.method.terrain_weight} = {fmt(e.contributions.terrain)}</p>
        <p>Components range from 0 to 100. Rainfall is scaled to 150 mm and slope to 60°, with values capped at 100.</p>
        <p>{e.completeness} · Weather retrieved {e.provenance.weather_retrieved_at ?? "unavailable"} · DEM {e.provenance.terrain ?? "unavailable"}</p>
        <p className="method">{e.limitations.join(" ")}</p>
      </article>}</div></div></section>
    </>}
  </>;
}
