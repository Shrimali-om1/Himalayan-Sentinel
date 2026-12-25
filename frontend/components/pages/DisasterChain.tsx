"use client";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { api } from "@/lib/api";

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
  useEffect(() => {
    api<{ data: Chain }>("/disaster-chain").then(r => setChain(r.data))
      .catch(e => setError(e.message)).finally(() => setLoading(false));
  }, []);
  const node = chain?.nodes.find(n => n.id === selected);
  const inputs = chain?.available_indicators;
  return <>
    <PageHeader eyebrow="Relationship explorer" title="Disaster Chain" description="Inspect seven possible stages and the evidence needed at each stage. Each arrow expresses a relationship to examine."/>
    {error && <div className="error" role="alert">{error}</div>}
    {loading && <p className="muted" role="status">Loading pathway and evidence…</p>}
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
