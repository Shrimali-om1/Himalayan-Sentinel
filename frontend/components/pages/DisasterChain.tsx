"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { api } from "@/lib/api";
import type { AnalyticalCell } from "@/types";

type Chain = {
  classification: string;
  notice: string;
  nodes: { id: string; label: string; type: string; evidence: string; indicators: string; status: string }[];
  edges: { source: string; target: string; relationship: string; status: string; confidence: string }[];
  available_indicators?: { terrain_mean_slope_degrees: number | null; rainfall_72h_mm: number | null; rainfall_classification: string; notice: string };
};

export function DisasterChain() {
  const [chain, setChain] = useState<Chain | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [cells, setCells] = useState<AnalyticalCell[]>([]);
  const [cellId, setCellId] = useState("");
  const [stages, setStages] = useState<{stage:string;status:string;evidence:unknown}[]>([]);
  useEffect(() => {
    api<{data:{cells:AnalyticalCell[]}}>("/analysis/screening").then(r => {
      setCells(r.data.cells); setCellId(r.data.cells[0]?.id ?? "");
    }).catch(e => setError(e.message));
  }, []);
  useEffect(() => {
    if (!cellId) return;
    let active = true;
    api<{data:{stages:typeof stages}}>(`/analysis/chain?cell_id=${encodeURIComponent(cellId)}`)
      .then(r => { if (active) setStages(r.data.stages); }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [cellId]);
  useEffect(() => {
    api<{ data: Chain }>("/disaster-chain").then(r => setChain(r.data))
      .catch(e => setError(e.message)).finally(() => setLoading(false));
  }, []);
  const node = chain?.nodes.find(n => n.id === selected);
  const inputs = chain?.available_indicators;
  return <>
    <PageHeader status="research prototype" notice="Experimental analysis. Review source provenance and limitations before interpreting results." eyebrow="Relationship explorer" title="Disaster Chain" description="Inspect seven possible stages and the evidence needed at each stage. Each arrow expresses a relationship to examine."/>
    {error && <div className="error" role="alert">{error}</div>}
    {loading && <p className="muted" role="status">Loading pathway and evidence…</p>}
    <section className="card"><h2>Evidence by screening cell</h2>
      <label>Cell <select value={cellId} onChange={e => setCellId(e.target.value)}>{cells.map(c => <option key={c.id}>{c.id}</option>)}</select></label>
      <div className="chain">{stages.map((s,i) => <div className="chain-node" key={s.stage}>{i+1}. {s.stage}<br/><small>{s.status}</small></div>)}</div>
      {stages.map(s => <details key={s.stage}><summary>{s.stage} · {s.status}</summary>
        <pre style={{whiteSpace:"pre-wrap", overflowWrap:"anywhere"}}>{s.evidence == null ? "No verified evidence available." : JSON.stringify(s.evidence, null, 2)}</pre>
      </details>)}
      <p className="notice">River proximity is a spatial relationship only. Downstream direction and inundation are unavailable without routing and hydraulic modelling.</p>
    </section>
    {chain && <>
      <section className="card">
        <div className="chain">{chain.nodes.map((item, index) => <div key={item.id} style={{ display: "contents" }}>
          <button className="chain-node" onClick={() => setSelected(item.id)}>{item.label}<br/><span className="muted small">{item.type}</span></button>
          {index < chain.nodes.length - 1 && <span className="arrow">→</span>}
        </div>)}</div>
        {node && <div className="method"><strong>{node.label}</strong><br/>Evidence basis: {node.evidence}<br/>Indicators to examine: {node.indicators}<br/>Current evidence status: {node.status}</div>}
        <p className="notice section-space">The order is a conceptual pathway. A preceding stage does not establish that the next stage occurred.</p>
      </section>
      {inputs && <section className="card section-space"><h2>Available area indicators</h2>
        <p>Mean terrain slope · {inputs.terrain_mean_slope_degrees == null ? "Unavailable" : `${inputs.terrain_mean_slope_degrees}°`}</p>
        <p>Previous 72h rainfall · {inputs.rainfall_72h_mm == null ? "Unavailable" : `${inputs.rainfall_72h_mm} mm`} · {inputs.rainfall_classification}</p>
        <p className="notice">{inputs.notice}</p>
      </section>}
      <section className="card section-space"><h2>Relationship evidence</h2>
        {chain.edges.map(edge => <div className="list-row" key={`${edge.source}-${edge.target}`}><div><strong>{edge.relationship}</strong><p>{edge.source} → {edge.target} · confidence: {edge.confidence}</p></div><StatusBadge value={edge.status}/></div>)}
        <p className="notice">{chain.notice}</p>
      </section>
    </>}
  </>;
}
