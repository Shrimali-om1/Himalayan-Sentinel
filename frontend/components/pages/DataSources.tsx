"use client";
import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { PageHeader } from "@/components/shared/PageHeader";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { api } from "@/lib/api";

type Source = {
  id: string; provider: string; dataset: string; category: string; classification: string;
  status: string; source_url: string | null; license_url?: string; coverage: string;
  record_count: number | null; limitation: string; last_retrieval?: string | null;
  categories?: Record<string, number>;
  provenance?: { downloaded_at?: string; source_last_modified?: string; license?: string; sha256?: string;
    tiles?: { downloaded_at: string; url: string; sha256: string }[] };
};

export function DataSources() {
  const [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    api<{ data: Source[] }>("/data-sources").then(r => setSources(r.data))
      .catch(e => setError(e.message)).finally(() => setLoading(false));
  }, []);
  return <>
    <PageHeader eyebrow="Provenance register" title="Data Sources" description="Review dataset availability, coverage, provenance and limitations."/>
    {error && <div className="error" role="alert">{error}</div>}
    <section className="card">
      {loading && <p className="muted" role="status">Loading source register…</p>}
      {!loading && !sources.length && !error && <p className="muted">No data sources are registered.</p>}
      {sources.map(source => {
        const download = source.provenance?.downloaded_at ?? source.provenance?.tiles?.[0]?.downloaded_at;
        return <article className="list-row" key={source.id}><div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <strong>{source.provider}</strong><StatusBadge value={source.status}/>
          </div>
          <p><strong>{source.dataset}</strong> · {source.category}</p>
          <p>Classification: {source.classification}<br/>Coverage: {source.coverage}<br/>
            Last retrieval or processing: {source.last_retrieval ? new Date(source.last_retrieval).toLocaleString() : "not recorded"}<br/>
            {download && <>Downloaded: {download}<br/></>}
            {source.provenance?.source_last_modified && <>Source updated: {source.provenance.source_last_modified}<br/></>}
            Records/features: {source.record_count ?? "on-demand / not stored"}<br/>Limitation: {source.limitation}</p>
          {source.categories && <p>{Object.entries(source.categories).map(([key, count]) => key + " " + count).join(" · ")}</p>}
          {source.source_url && <a className="small" style={{ color: "var(--mint)" }} href={source.source_url} target="_blank" rel="noreferrer">Source <ExternalLink size={11}/></a>}
          {source.license_url && <a className="small" style={{ color: "var(--mint)", marginLeft: 12 }} href={source.license_url} target="_blank" rel="noreferrer">License and attribution <ExternalLink size={11}/></a>}
        </div></article>;
      })}
    </section>
  </>;
}
