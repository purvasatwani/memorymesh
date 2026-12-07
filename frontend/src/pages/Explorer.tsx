import React, { useState } from "react";
import { api, fmtDate, fmtDT } from "../api";
import { Badge, Btn, Card, ConfBar, Drawer, Empty, ErrorBox, Input, Select, Spinner, StatusBadge, Table, Td, useAsync } from "../ui";
import { useMe } from "../App";

export function MemoryDetail({ id, onClose, onChange }: { id: number | null; onClose: () => void; onChange?: () => void }) {
  const me = useMe();
  const d = useAsync(() => (id ? api(`/memories/${id}`) : Promise.resolve(null)), [id]);
  const h = useAsync(() => (id ? api(`/memories/${id}/history`) : Promise.resolve(null)), [id]);
  const m = d.data;
  const act = async (fn: () => Promise<any>) => { try { await fn(); onChange?.(); onClose(); } catch (e: any) { alert(e.message); } };
  return (
    <Drawer open={id !== null} onClose={onClose} title={m ? `${m.entity}: ${m.attribute_label}` : "Memory"}>
      {d.loading || !m ? <Spinner /> : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2"><StatusBadge s={m.status} /><Badge tone="violet">{m.lifecycle.replace(/_/g, " ")}</Badge><Badge>{m.evidence_type.replace("_", " ")}</Badge>{m.validity_uncertain && <Badge tone="warn">validity uncertain</Badge>}</div>
          <div className="font-display text-2xl">{m.value}</div>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            {([["Valid from", fmtDate(m.valid_from)], ["Valid to", m.valid_to ? fmtDate(m.valid_to) : "open"], ["Recorded (system learned)", fmtDT(m.recorded_at)], ["Superseded at", m.superseded_at ? fmtDT(m.superseded_at) : "–"],
               ["Scope / context", [m.scope, m.permanence, m.mode].filter(Boolean).join(", ") || "none stated"], ["Speaker", [m.speaker, m.speaker_role].filter(Boolean).join(" / ") || "unknown"], ["Previous value", m.old_value ?? "unknown"], ["Extraction", `${m.extraction_method} (parse confidence ${m.extraction_confidence})`]] as [string, string][]).map(([k, v]) => <div key={k}><dt className="text-xs text-mute">{k}</dt><dd>{v}</dd></div>)}
          </dl>
          {m.date_notes.length > 0 && <p className="text-xs text-warn">Date notes: {m.date_notes.join("; ")}</p>}
          <section><h3 className="mb-2 font-medium">Why this confidence ({Math.round(m.confidence)}/100)</h3>
            {m.confidence_breakdown?.contributions && <div className="space-y-1.5 text-sm">
              {Object.entries(m.confidence_breakdown.contributions).map(([k, v]) => <div key={k} className="flex items-center gap-3"><span className="w-28 text-mute">{k}</span><div className="h-1.5 flex-1 overflow-hidden rounded bg-surface2"><div className="h-full bg-violet" style={{ width: `${Math.min(100, (v as number) * 4)}%` }} /></div><span className="num w-12 text-right">+{(v as number).toFixed(1)}</span></div>)}
              {m.confidence_breakdown.contradiction_penalty > 0 && <div className="text-bad">Contradiction penalty −{m.confidence_breakdown.contradiction_penalty}: {m.confidence_breakdown.penalty_notes.join("; ")}</div>}
              <ul className="mt-2 list-disc pl-5 text-xs text-mute">{m.confidence_summary.map((s: string) => <li key={s}>{s}</li>)}</ul>
              {m.confidence_breakdown.history?.slice().reverse().map((x: any, i: number) => <div key={i} className="text-xs text-mute">{fmtDT(x.at)}: {x.explanation}</div>)}
            </div>}
            <p className="mt-2 text-xs text-mute">Heuristic score, not a calibrated probability. Parse confidence is separate.</p></section>
          <section><h3 className="mb-2 font-medium">Provenance</h3>
            <div className="rounded-lg border border-line p-3 text-sm"><div><b>{m.source.name}</b> · {m.source.source_type.replace("_", " ")} · {m.source.verification_status}</div>
              <div className="text-mute">Author: {m.source.author ?? "unknown"}{m.source.author_role ? ` (${m.source.author_role})` : ""} · reliability {m.source.reliability} ({m.source.reliability_basis})</div>
              <blockquote className="mt-2 border-l-2 border-violet pl-3 text-mute">{m.excerpt}</blockquote>
              {m.additional_sources?.map((s: any) => <div key={s.id + s.role} className="mt-2 text-xs text-mute">+ {s.role}: {s.name} (reliability {s.reliability})</div>)}</div></section>
          {m.conflicts.length > 0 && <section><h3 className="mb-2 font-medium">Conflicts</h3>{m.conflicts.map((c: any) => <div key={c.id} className="mb-1 text-sm"><Badge tone={c.status === "open" ? "warn" : "mute"}>{c.type.replace(/_/g, " ")}</Badge> <span className="text-mute">{c.explanation}</span></div>)}</section>}
          <section><h3 className="mb-2 font-medium">Decisions</h3>{m.decisions.map((x: any) => <div key={x.id} className="mb-2 text-sm"><Badge tone="violet">{x.outcome}</Badge> <span className="text-xs text-mute">{x.action} · {x.type}</span><div className="text-mute">{x.explanation}</div></div>)}</section>
          <section><h3 className="mb-2 font-medium">Version history of this attribute</h3>
            {h.loading ? <Spinner /> : <ol className="space-y-2 border-l border-line pl-4 text-sm">{h.data?.lineage.map((x: any) => <li key={x.id} className={x.id === m.id ? "text-ink" : "text-mute"}><span className="num">{fmtDate(x.effective_start)} → {x.valid_to ? fmtDate(x.valid_to) : "now"}</span>: {x.value} <StatusBadge s={x.status} /></li>)}</ol>}
            {h.data?.versions.length > 0 && <ul className="mt-2 text-xs text-mute">{h.data.versions.map((v: any) => <li key={v.version}>v{v.version} · {v.change_type}: {v.reason.slice(0, 140)}</li>)}</ul>}</section>
          {me.role === "admin" && m.status !== "pending" && <div className="flex gap-2 border-t border-line pt-4"><Btn variant="ghost" onClick={() => act(() => api(`/memories/${m.id}/archive`, { method: "POST", body: {} }))}>Archive</Btn><Btn variant="danger" onClick={() => confirm("Permanently delete this memory, its graph edges, versions and conflicts?") && act(() => api(`/memories/${m.id}`, { method: "DELETE" }))}>Delete permanently</Btn></div>}
        </div>
      )}
    </Drawer>
  );
}

export default function Explorer() {
  const [f, setF] = useState({ q: "", status: "", lifecycle: "", min_conf: "" });
  const [sel, setSel] = useState<number | null>(null);
  const { data, error, loading, reload } = useAsync(() => api("/memories", { params: { ...f, limit: 500 } }), [f.q, f.status, f.lifecycle, f.min_conf]);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Memory Explorer</h1>
      <div className="flex flex-wrap gap-2">
        <Input className="max-w-xs" placeholder="Search entity, attribute or value" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Search" />
        <Select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label="Status"><option value="">All statuses</option>{["active", "historical", "pending", "rejected", "corrected", "archived"].map((s) => <option key={s}>{s}</option>)}</Select>
        <Select value={f.lifecycle} onChange={(e) => setF({ ...f, lifecycle: e.target.value })} aria-label="Lifecycle"><option value="">All lifecycles</option>{["permanent_until_updated", "temporary", "event_based", "time_sensitive", "historical", "expired", "pending_verification"].map((s) => <option key={s} value={s}>{s.replace(/_/g, " ")}</option>)}</Select>
        <Select value={f.min_conf} onChange={(e) => setF({ ...f, min_conf: e.target.value })} aria-label="Minimum confidence"><option value="">Any confidence</option><option value="60">≥ 60</option><option value="75">≥ 75</option></Select>
      </div>
      {error && <ErrorBox msg={error} />}
      <Card>{loading ? <Spinner /> : !data?.items.length ? <Empty>No memories match.</Empty> : (
        <Table head={["Entity", "Attribute", "Value", "Confidence", "Validity", "Source", "Status"]}>
          {data.items.map((m: any) => (
            <tr key={m.id} className="cursor-pointer border-b border-line/60 hover:bg-surface2" onClick={() => setSel(m.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setSel(m.id)}>
              <Td><div className="font-medium">{m.entity}</div><div className="text-xs text-mute">{m.entity_type}</div></Td>
              <Td>{m.attribute_label}{m.scope && <div className="text-xs text-mute">{m.scope}</div>}</Td>
              <Td><div>{m.value}</div>{(m.permanence || m.mode || m.speaker_role) && <div className="text-xs text-mute">{[m.permanence, m.mode, m.speaker_role].filter(Boolean).join(", ")}</div>}</Td>
              <Td><ConfBar v={m.confidence} /></Td>
              <Td className="num text-xs">{fmtDate(m.effective_start)} → {m.valid_to ? fmtDate(m.valid_to) : "open"}</Td>
              <Td><div>{m.source_name}</div><div className="text-xs text-mute">{m.source_type?.replace("_", " ")} · {m.source_reliability}</div></Td>
              <Td><StatusBadge s={m.status} /></Td>
            </tr>))}
        </Table>)}</Card>
      <p className="text-xs text-mute">{data?.total ?? 0} memories. Click a row for provenance, confidence reasoning and history.</p>
      <MemoryDetail id={sel} onClose={() => setSel(null)} onChange={reload} />
    </div>
  );
}
