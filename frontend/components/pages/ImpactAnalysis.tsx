"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shared/PageHeader";
import { SentinelMap } from "@/components/maps/SentinelMap";
import { api } from "@/lib/api";
import type { AnalyticalCell, PointFeature } from "@/types";

type Exposure = { assets: (PointFeature & { distance_meters: number; intersects: boolean; source: string })[];
  category_summary: { category: string; count: number; intersecting: number; road_length_m: number }[];
  total: number; offset: number; limit: number; notice: string };
type Area = { boundary: { type: string; coordinates: unknown } };
const categories = ["all", "road", "bridge", "river", "healthcare", "school", "building", "settlement"];
export function ImpactAnalysis() {
  const [cells, setCells] = useState<AnalyticalCell[]>([]);
  const [area, setArea] = useState<Area | null>(null);
  const [ids, setIds] = useState<string[]>([]);
  const [buffer, setBuffer] = useState(2000);
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [appliedIds, setAppliedIds] = useState<string[]>([]);
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<Exposure | null>(null);
  const [selection, setSelection] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([api<{data:{cells:AnalyticalCell[]}}>("/analysis/screening"), api<{data:Area[]}>("/study-areas")])
      .then(([a,b]) => { if (active) {
        const initial = a.data.cells.slice(0,1).map(c => c.id);
        setCells(a.data.cells); setArea(b.data[0]); setIds(initial); setAppliedIds(initial);
        if (initial.length) setQuery(new URLSearchParams({cell_ids:initial.join(","), buffer_meters:"2000"}).toString());
      } })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!query) return;
    let active = true;
    api<{data:Exposure}>(`/analysis/exposure?${query}&offset=${offset}&limit=50`)
      .then(r => { if (active) { setResult(r.data); setError(""); } })
      .catch(e => { if (active) { setResult(null); setError(e.message); } });
    return () => { active = false; };
  }, [query, offset]);
  function run() {
    if (!ids.length || !Number.isInteger(buffer) || buffer < 0 || buffer > 10000) { setError("Select cells and a buffer from 0 to 10,000 m."); return; }
    setOffset(0); setAppliedIds(ids); setQuery(new URLSearchParams({cell_ids:ids.join(","), buffer_meters:String(buffer), ...(category === "all" ? {} : {category})}).toString());
  }
  return <>
    <PageHeader status="research prototype" notice="Experimental analysis. Review source provenance and limitations before interpreting results." eyebrow="Spatial screening" title="Impact Analysis" description="Explore unique OSM features intersecting or near selected screening cells."/>
    <section className="card"><h2>Analysis area</h2>
      <label>Screening cells (select multiple) <select multiple size={5} value={ids} onChange={e => setIds(Array.from(e.target.selectedOptions, o => o.value))}>{cells.map(c => <option key={c.id}>{c.id}</option>)}</select></label>
      <div className="grid three"><label>Buffer (m)<input type="number" min={0} max={10000} value={buffer} onChange={e => setBuffer(Number(e.target.value))}/></label>
      <label>Category<select value={category} onChange={e => setCategory(e.target.value)}>{categories.map(c => <option key={c}>{c}</option>)}</select></label>
      <button className="button" onClick={run}>Recalculate</button></div>
      {error && <p className="error">{error}</p>}
    </section>
    {result && <section className="card section-space"><h2>Potential exposure · {result.total} unique features</h2>
      <p className="notice">{result.notice} Inventory coverage is incomplete. Road feature counts represent OSM segments.</p>
      {result.category_summary.map(row => <p key={row.category}>{row.category} · {row.count} nearby · {row.intersecting} intersecting{row.category === "road" ? ` · ${row.road_length_m.toFixed(0)} m intersecting` : ""}</p>)}
      <div className="grid two"><SentinelMap hazards={cells.filter(c => appliedIds.includes(c.id))} assets={result.assets} boundary={area?.boundary} onSelect={item => setSelection(item.title + " · " + item.detail)}/>
      <div><h3>Features · page {offset / 50 + 1}</h3>{selection && <p>{selection}</p>}
      {result.assets.map(a => <div className="list-row" key={a.id}><button onClick={() => setSelection(`${a.name} · ${a.id}`)}>{a.name}</button><span>{a.distance_meters} m · {a.category}</span></div>)}
      <button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button> <button disabled={offset + 50 >= result.total} onClick={() => setOffset(offset + 50)}>Next</button></div></div>
    </section>}
  </>;
}
