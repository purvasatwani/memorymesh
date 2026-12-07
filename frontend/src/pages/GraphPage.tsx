import React, { useState } from "react";
import { api } from "../api";
import GraphView, { Legend } from "../GraphView";
import { Badge, Card, ErrorBox, Input, Spinner, StatusBadge, useAsync } from "../ui";

export default function GraphPage() {
  const [src, setSrc] = useState(true);
  const [per, setPer] = useState(false);
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const g = useAsync(() => api("/graph", { params: { include_sources: src, include_periods: per } }), [src, per]);
  const n = useAsync(() => (sel ? api(`/graph/node/${sel}`) : Promise.resolve(null)), [sel]);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Knowledge Graph</h1>
      <p className="max-w-3xl text-mute">Built live from the memory database: change a memory and the graph changes. Click a node to inspect it; red marks open conflicts, dashed amber marks unverified pending claims.</p>
      <div className="flex flex-wrap items-center gap-4"><Input className="max-w-xs" placeholder="Search nodes…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search nodes" />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={src} onChange={(e) => setSrc(e.target.checked)} />Sources</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={per} onChange={(e) => setPer(e.target.checked)} />Validity periods</label>
        {g.data && <span className="text-xs text-mute">{g.data.stats.nodes} nodes · {g.data.stats.edges} edges · {g.data.stats.conflict_edges} conflict edge(s)</span>}</div>
      <Legend />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">{g.loading ? <Spinner /> : g.error ? <ErrorBox msg={g.error} /> : g.data.nodes.length ? <GraphView data={g.data} search={q} onSelect={setSel} height={560} /> : <div className="rounded-lg border border-dashed border-line p-10 text-center text-mute">The graph is empty. Add information or load the demo.</div>}</div>
        <Card title="Node details">{!sel ? <p className="text-mute">Select a node.</p> : n.loading ? <Spinner /> : n.data ? (
          <div className="space-y-2 text-sm">
            {n.data.type === "entity" ? <><div className="font-display text-lg">{n.data.name}</div><Badge>{n.data.entity_type}</Badge>
              {n.data.aliases.length > 0 && <div className="text-xs text-mute">Also known as: {n.data.aliases.join(", ")}</div>}
              <ul className="mt-2 space-y-1">{n.data.memories.map((m: any) => <li key={m.id}>{m.attribute_label}: <b>{m.value}</b> <StatusBadge s={m.status} /></li>)}</ul></>
              : <><div className="font-display text-lg">{n.data.attribute_label}: {n.data.value}</div><StatusBadge s={n.data.status} />
                <div className="text-mute">Entity: {n.data.entity} · confidence {Math.round(n.data.confidence)}</div>
                <div className="text-mute">Valid {n.data.effective_start?.slice(0, 10)} → {n.data.valid_to?.slice(0, 10) ?? "open"}</div>
                <div className="text-mute">Source: {n.data.source_name} ({n.data.source_reliability})</div><blockquote className="border-l-2 border-violet pl-2 text-mute">{n.data.excerpt}</blockquote></>}
          </div>) : null}</Card>
      </div>
    </div>
  );
}
