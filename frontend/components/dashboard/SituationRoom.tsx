"use client";

import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { AlertTriangle, CloudRain, MapPinned, Mountain, RefreshCw } from "lucide-react";
import { RainfallChart } from "@/components/charts/RainfallChart";
import { SentinelMap } from "@/components/maps/SentinelMap";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { api } from "@/lib/api";
import type { AnalyticalCell, HazardCell, PointFeature, Weather, TerrainLayers } from "@/types";
import Link from "next/link";

type Source = Record<string, unknown>;
type StudyArea = { id: string; name: string; boundary: { type: string; coordinates: unknown }; classification: string };
type Load = { weather: Weather; cells: HazardCell[]; assets: PointFeature[]; sources: Source[]; area: StudyArea; terrain: TerrainLayers };
type LiveWeather = { status: string; provider: string; classification: string; retrieved_at?: string; current?: { time?: string; precipitation?: number | null }; hourly: { time: string; precipitation_mm: number | null }[]; rainfall_24h_mm: number | null; rainfall_72h_mm: number | null; forecast_24h_mm: number | null; units?: string; timezone?: string; notice: string };

export function SituationRoom() {
  const [data, setData] = useState<Load | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selection, setSelection] = useState<{ title: string; detail: string } | null>(null);
  const [grid, setGrid] = useState<AnalyticalCell[] | null>(null);
  const [exposure, setExposure] = useState<number | null>(null);
  const [freshness, setFreshness] = useState<{status: string; retrieved_at?: string} | null>(null);
  const load = useCallback(async () => {
    setError(null);
    try {
      const [demo, live, hazard, assets, sources, areas, terrain] = await Promise.all([
        api<{ data: Weather }>("/weather/summary"),
        api<{ data: LiveWeather }>("/weather/live").catch(() => null),
        api<{ data: { cells: AnalyticalCell[] } }>("/analysis/screening"),
        api<{ data: PointFeature[] }>("/exposure/assets"),
        api<{ data: Source[] }>("/data-sources"),
        api<{ data: StudyArea[] }>("/study-areas"),
        api<{ data: TerrainLayers }>("/terrain/status"),
      ]);
      const measured = live?.data.status === "connected" ? live.data : null;
      const weather: Weather = measured ? {
        status: measured.status, classification: measured.classification, provider: measured.provider,
        timestamp: measured.current?.time ?? measured.retrieved_at ?? "timestamp unavailable",
        rainfall_24h_mm: measured.rainfall_24h_mm, rainfall_72h_mm: measured.rainfall_72h_mm,
        forecast_24h_mm: measured.forecast_24h_mm, latest_precipitation_mm: measured.current?.precipitation ?? null,
        units: measured.units ?? "mm", timezone: measured.timezone ?? "UTC",
        hourly: measured.hourly.map(row => ({ time: row.time.slice(11, 16), precipitation: row.precipitation_mm })), notice: measured.notice,
      } : { ...demo.data, status: live ? live.data.status : "unavailable", classification: "illustrative", notice: `${demo.data.notice} Live Open-Meteo data is currently unavailable; this chart uses a separate deterministic fixture.` };
      setData({ weather, cells: hazard.data.cells, assets: assets.data, sources: sources.data, area: areas.data[0], terrain: terrain.data });
      setGrid(hazard.data.cells);
      setExposure(null);
      setFreshness(null);
      api<{data: {high_cell_intersecting_features: number | null; weather: {status: string; retrieved_at?: string}}}>("/analysis/overview")
        .then(r => { setExposure(r.data.high_cell_intersecting_features); setFreshness(r.data.weather); }).catch(() => {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reach the API");
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const value = (amount: number | null | undefined) => amount == null ? "Unavailable" : `${amount} mm`;
  return <><PageHeader status="research prototype" notice="Experimental screening. Review source provenance and limitations." eyebrow="Operational overview" title="Situation Room" description="Weather conditions, experimental screening, and mapped infrastructure for the selected pilot area." />
    {error && <div className="error" role="alert">API unavailable: {error}. Start the FastAPI backend on port 8000, then <button className="button ghost" onClick={() => void load()}>retry</button>.</div>}
    {!data && !error && <div className="loading">Loading study area and available provider data…</div>}
    {data && <><div className="notice section-space">Selected area: <strong>{data.area.name}</strong> · boundary classification: {data.area.classification}. {data.area.classification === "illustrative" ? "The outline is a demonstration rectangle, not an administrative boundary." : ""}</div>
      <section className="card section-space"><h2>Analytical overview</h2>
        <p>{grid ? ["low","moderate","high","unavailable"].map(level => `${level}: ${grid.filter(c => c.screening_classification === level).length}`).join(" · ") : "Screening distribution unavailable"}</p>
        <p className="small">Experimental grid screening using shared centroid model rainfall and local DEM slope. Review input timestamps and gaps before interpreting results.</p>
        <p>Features intersecting high screening cells · {exposure ?? "Unavailable"} · proximity does not establish damage.</p>
        <p>Weather model · {freshness?.status ?? "Unavailable"} · retrieved {freshness?.retrieved_at ?? "unavailable"}</p>
        <p className="small">Inventory · {["road","bridge","river","healthcare","school","building","settlement"].map(category => `${category} ${data.assets.filter(a => a.category === category).length}`).join(" · ")}</p>
        <Link href="/hazard-analysis">Explore screening</Link> · <Link href="/impact-analysis">Review potential exposure</Link>
      </section>
      <div className="grid stats"><Metric icon={<CloudRain size={18}/>} label={`Rainfall · previous 24h · ${data.weather.classification}`} value={value(data.weather.rainfall_24h_mm)} sub={`${data.weather.provider} · ${data.weather.timezone ?? "UTC"}`}/><Metric icon={<Mountain size={18}/>} label="High screening cells" value={`${data.cells.filter(c => c.screening_classification === "high").length}`} sub="Experimental classifications"/><Metric icon={<MapPinned size={18}/>} label="Mapped infrastructure features" value={`${data.assets.length}`} sub={data.assets.every(a => a.classification === "real provider data") ? "OSM provider records; may be incomplete" : "Illustrative demo features"}/><Metric icon={<AlertTriangle size={18}/>} label="DEM availability" value={data.terrain.status === "available" ? "Available" : "Unavailable"} sub={`${data.terrain.source ?? "No terrain source"} · ${data.terrain.retrieved_at ?? "no timestamp"}`}/></div>
      <div className="grid two"><section className="card"><div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}><h2>Map workspace</h2><button className="button ghost" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button></div><SentinelMap hazards={grid ?? data.cells} assets={data.assets} boundary={data.area.boundary} terrain={data.terrain} onSelect={setSelection}/>{selection && <div className="method section-space"><strong>{selection.title}</strong><br />{selection.detail}</div>}</section><section className="card"><h2>Precipitation indicator</h2><p className="small">{data.weather.provider} · {data.weather.timestamp} · mm · {data.weather.classification}</p><RainfallChart weather={data.weather}/><div className="grid three"><div><div className="metric-label">Last 24h</div><strong>{value(data.weather.rainfall_24h_mm)}</strong></div><div><div className="metric-label">Last 72h</div><strong>{value(data.weather.rainfall_72h_mm)}</strong></div><div><div className="metric-label">Next 24h</div><strong>{value(data.weather.forecast_24h_mm)}</strong></div></div><p className="method section-space">{data.weather.notice}</p></section></div>
      <div className="grid two section-space"><section className="card"><h2>Screening watchlist</h2>{data.cells.length ? data.cells.map(cell => <div className="list-row" key={cell.id}><div><strong>{cell.name}</strong><p>{cell.method}</p></div><div style={{ textAlign: "right" }}><StatusBadge value={cell.screening_classification}/><div className="small muted" style={{ marginTop: 6 }}>{cell.screening_score}/100</div></div></div>) : <p className="muted">No screening cells are available.</p>}</section><section className="card"><h2>Source status</h2>{data.sources.map(source => <div className="source-row" key={String(source.id)}><div><strong>{String(source.provider)}</strong><p>{String(source.dataset)}{source.last_retrieval ? ` · retrieved ${String(source.last_retrieval)}` : ""}</p></div><StatusBadge value={String(source.id) === "open-meteo" ? (data.weather.status === "connected" ? "connected" : "unavailable; demo shown") : String(source.status)} /></div>)}</section></div></>}
  </>;
}

function Metric({ icon, label, value, sub }: { icon: ReactNode; label: string; value: string; sub: string }) { return <div className="card"><div style={{ color: "var(--mint)" }}>{icon}</div><div className="metric-label">{label}</div><div className="metric-value" style={{fontSize: value === "Unavailable" ? 20 : undefined}}>{value}</div><div className="metric-sub">{sub}</div></div>; }
