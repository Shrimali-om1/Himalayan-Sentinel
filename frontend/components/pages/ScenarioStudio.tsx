"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { api } from "@/lib/api";

type CellResult = {
  id: string;
  baseline_score: number | null;
  scenario_score: number | null;
  scenario_classification: string;
};
type Scenario = {
  id: number;
  name: string;
  rainfall_adjustment: number;
  classification: string;
  created_at?: string;
  results: {
    cells: CellResult[];
    summary: Record<string, number>;
    baseline_summary?: Record<string, number>;
    exposure_high_cells?: Record<string, { category: string; count: number }[] | null>;
    method: string;
  };
};

export function ScenarioStudio() {
  const [name, setName] = useState("Higher rainfall sensitivity");
  const [adjustment, setAdjustment] = useState(25);
  const [weight, setWeight] = useState(0.45);
  const [moderate, setModerate] = useState(40);
  const [high, setHigh] = useState(65);
  const [result, setResult] = useState<Scenario | null>(null);
  const [saved, setSaved] = useState<Scenario[]>([]);
  const [comparisonId, setComparisonId] = useState("");
  const [replay, setReplay] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [loadingSaved, setLoadingSaved] = useState(true);

  const refresh = useCallback(async () => {
    setLoadingSaved(true);
    try {
      const response = await api<{ data: Scenario[] }>("/scenarios");
      setSaved(response.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to retrieve saved scenarios");
    } finally {
      setLoadingSaved(false);
    }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");
    setReplay("");
    try {
      const response = await api<{ data: Scenario }>("/analysis/scenarios", {
        method: "POST",
        body: JSON.stringify({
          name,
          rainfall_adjustment: adjustment,
          rainfall_weight: weight,
          moderate_threshold: moderate,
          high_threshold: high,
        }),
      });
      setResult(response.data);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scenario failed");
    } finally {
      setLoading(false);
    }
  }

  async function verifyReplay() {
    if (!result) return;
    setReplay("");
    try {
      const response = await api<{ data: { matches_saved_scores: boolean; notice: string } }>(
        `/analysis/scenarios/${result.id}/replay`
      );
      setReplay(`${response.data.matches_saved_scores ? "Saved scores reproduced" : "Scores differ"}. ${response.data.notice}`);
    } catch (err) {
      setReplay(err instanceof Error ? err.message : "Replay unavailable");
    }
  }

  function reset() {
    setName("Baseline comparison");
    setAdjustment(0);
    setWeight(0.45);
    setModerate(40);
    setHigh(65);
  }

  const comparison = saved.find(s => String(s.id) === comparisonId);
  const chartData = useMemo(() => result?.results.cells.map(cell => ({
    id: cell.id,
    baseline: cell.baseline_score,
    current: cell.scenario_score,
    comparison: comparison?.results.cells.find(other => other.id === cell.id)?.scenario_score,
  })), [result, comparison]);

  return <>
    <PageHeader status="research prototype" notice="Experimental analysis. Review source provenance and limitations before interpreting results."
      eyebrow="Simulated sensitivity" title="Scenario Studio"
      description="Save and compare hypothetical rainfall sensitivity assumptions against a captured screening baseline."/>
    <div className="grid two">
      <form className="card form-grid" onSubmit={submit}>
        <h2>Scenario assumptions</h2>
        <div className="field">
          <label htmlFor="scenario-name">Scenario name</label>
          <input id="scenario-name" value={name} onChange={e => setName(e.target.value)} required minLength={3}/>
        </div>
        <div className="field">
          <label htmlFor="rainfall-adjustment">Rainfall adjustment: {adjustment}%</label>
          <input id="rainfall-adjustment" type="range" min="-50" max="200" value={adjustment} onChange={e => setAdjustment(Number(e.target.value))}/>
        </div>
        <label>Rainfall weight {weight.toFixed(2)}
          <input type="range" min="0" max="1" step="0.05" value={weight} onChange={e => setWeight(Number(e.target.value))}/>
        </label>
        <p>Terrain weight {(1 - weight).toFixed(2)}</p>
        <label>Moderate threshold <input type="number" min={1} max={99} value={moderate} onChange={e => setModerate(Number(e.target.value))}/></label>
        <label>High threshold <input type="number" min={2} max={100} value={high} onChange={e => setHigh(Number(e.target.value))}/></label>
        <p className="method">The multiplier changes the captured 72h model rainfall. Terrain remains fixed. No flood simulation is run.</p>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="button" disabled={loading}>{loading ? "Calculating…" : "Run and save scenario"}</button>
          <button className="button ghost" type="button" onClick={reset}>Reset to baseline</button>
        </div>
        {error && <div className="error" role="alert">{error}</div>}
      </form>
      <div className="card">
        <h2>Saved scenarios</h2>
        {loadingSaved && <p className="muted" role="status">Loading saved scenarios…</p>}
        {!loadingSaved && !saved.length && !error && <p className="muted">No saved scenarios yet. Run one to add it to the local database.</p>}
        {saved.map(item => <div className="list-row" key={item.id}>
          <div><strong>{item.name}</strong><p>{item.rainfall_adjustment > 0 ? "+" : ""}{item.rainfall_adjustment}% rainfall · {item.created_at ? new Date(item.created_at).toLocaleString() : "saved"}</p></div>
          <div><StatusBadge value={item.classification}/> <button type="button" onClick={() => { setResult(item); setReplay(""); setComparisonId(""); }}>View</button></div>
        </div>)}
      </div>
    </div>
    <section className="card section-space">
      <h2>Interpretation</h2>
      <p className="notice">SIMULATED SCENARIO — a rainfall sensitivity assumption is not a forecast, observed event, hydrologic simulation, or probability estimate.</p>
    </section>
    {result && <section className="card section-space">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <div><h2>{result.name}</h2><p>{result.rainfall_adjustment > 0 ? "+" : ""}{result.rainfall_adjustment}% rainfall adjustment · saved as scenario {result.id}</p></div>
        <span className="badge simulated">{result.classification}</span>
      </div>
      <button type="button" onClick={() => void verifyReplay()}>Verify saved score replay</button> {replay && <span role="status">{replay}</span>}
      <table><caption>Category distribution</caption><thead><tr><th>Category</th><th>Baseline</th><th>Scenario</th></tr></thead>
        <tbody>{["low", "moderate", "high", "unavailable"].map(level => <tr key={level}><th>{level}</th><td>{result.results.baseline_summary?.[level] ?? "Unavailable"}</td><td>{result.results.summary[level] ?? "Unavailable"}</td></tr>)}</tbody>
      </table>
      {result.results.exposure_high_cells && <div>{Object.entries(result.results.exposure_high_cells).map(([key, rows]) =>
        <p key={key}>{key} high-cell intersections · {rows?.reduce((n, row) => n + row.count, 0) ?? "Unavailable"} unique features</p>)}</div>}
      <div className="field" style={{ maxWidth: 360 }}>
        <label htmlFor="scenario-compare">Compare with saved scenario</label>
        <select id="scenario-compare" value={comparisonId} onChange={e => setComparisonId(e.target.value)}>
          <option value="">Baseline only</option>
          {saved.filter(item => item.id !== result.id).map(item => <option key={item.id} value={item.id}>{item.name} ({item.rainfall_adjustment}%)</option>)}
        </select>
      </div>
      {comparison && <p className="small">Scores are aligned by grid ID. Check each saved baseline timestamp and boundary before comparing.</p>}
      <div className="chart"><ResponsiveContainer width="100%" height="100%">
        <BarChart data={chartData}><CartesianGrid stroke="#24443b" vertical={false}/><XAxis dataKey="id" tick={{ fill: "#91a3aa", fontSize: 11 }}/>
          <YAxis domain={[0, 100]} tick={{ fill: "#91a3aa", fontSize: 11 }}/><Tooltip contentStyle={{ background: "#0c201c", border: "1px solid #315447" }}/><Legend/>
          <Bar dataKey="baseline" name="Baseline" fill="#75b8ff" radius={[3,3,0,0]}/><Bar dataKey="current" name="Current scenario" fill="#f4c66b" radius={[3,3,0,0]}/>
          {comparison && <Bar dataKey="comparison" name={comparison.name} fill="#8dd7ad" radius={[3,3,0,0]}/>}
        </BarChart>
      </ResponsiveContainer></div>
      <p className="method">{result.results.method}</p>
    </section>}
  </>;
}
