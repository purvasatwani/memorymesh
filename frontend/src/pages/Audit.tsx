import React, { useState } from "react";
import { api, fmtDT } from "../api";
import { Badge, Btn, Card, Drawer, Empty, OutcomeBadge, Spinner, StatusBadge, Table, Td, useAsync } from "../ui";
import { MemoryDetail } from "./Explorer";

export default function Audit() {
  const [tab, setTab] = useState("sources");
  const [src, setSrc] = useState<number | null>(null);
  const [mem, setMem] = useState<number | null>(null);
  const s = useAsync(() => api("/sources"), []);
  const d = useAsync(() => api("/decisions", { params: { limit: 200 } }), []);
  const a = useAsync(() => api("/audit", { params: { limit: 200 } }).catch(() => []), []);
  const v = useAsync(() => api("/verifications"), []);
  const sd = useAsync(() => (src ? api(`/sources/${src}`) : Promise.resolve(null)), [src]);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Sources & Audit Centre</h1>
      <div className="flex flex-wrap gap-2">{[["sources", "Sources"], ["decisions", "Memory decisions"], ["verifications", "Verification queue"], ["audit", "Audit log"]].map(([k, l]) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setTab(k)}>{l}</Btn>)}</div>
      <Card>
        {tab === "sources" && (s.loading ? <Spinner /> : !s.data?.length ? <Empty>No sources yet.</Empty> : <Table head={["Source", "Type", "Author", "Reliability", "Verification", "Extraction", "Memories", "Submitted"]}>{s.data.map((x: any) => <tr key={x.id} className="cursor-pointer border-b border-line/60 hover:bg-surface2" onClick={() => setSrc(x.id)}><Td>{x.name}{x.risk_flags.length > 0 && <Badge tone="bad">flagged</Badge>}</Td><Td>{x.source_type.replace("_", " ")}</Td><Td>{x.author ?? "unknown"}</Td><Td className="num">{x.reliability}</Td><Td><Badge tone={x.verification_status === "verified" ? "ok" : x.verification_status === "flagged" ? "bad" : "mute"}>{x.verification_status}</Badge></Td><Td>{x.extraction_method} · {x.extraction_status}</Td><Td className="num">{x.memory_count}</Td><Td className="num text-xs">{fmtDT(x.submitted_at)}{x.simulated_time && " (simulated)"}</Td></tr>)}</Table>)}
        {tab === "decisions" && (d.loading ? <Spinner /> : <Table head={["When", "Outcome", "Action", "Statement", "Explanation", ""]}>{d.data?.map((x: any) => <tr key={x.id} className="border-b border-line/60"><Td className="num text-xs">{fmtDT(x.created_at)}</Td><Td><OutcomeBadge o={x.outcome} />{x.type === "human" && <Badge tone="violet">human</Badge>}</Td><Td className="text-xs">{x.action}</Td><Td className="max-w-xs">{x.statement}</Td><Td className="max-w-md text-mute">{x.explanation}</Td><Td>{x.memory_id && <Btn variant="ghost" onClick={() => setMem(x.memory_id)}>#{x.memory_id}</Btn>}</Td></tr>)}</Table>)}
        {tab === "verifications" && (v.loading ? <Spinner /> : !v.data?.length ? <Empty>No verification requests.</Empty> : <Table head={["Status", "Memory", "Reason", "Impact", "Requested"]}>{v.data.map((x: any) => <tr key={x.id} className="border-b border-line/60"><Td><StatusBadge s={x.status} /></Td><Td>{x.memory?.entity}: {x.memory?.value}</Td><Td className="max-w-md text-mute">{x.reason}</Td><Td>{x.impact ? <Badge tone="bad">{x.impact.severity}</Badge> : "–"}</Td><Td className="num text-xs">{fmtDT(x.requested_at)}</Td></tr>)}</Table>)}
        {tab === "audit" && (a.loading ? <Spinner /> : <Table head={["When", "Action", "Object", "Details"]}>{a.data?.map((x: any) => <tr key={x.id} className="border-b border-line/60"><Td className="num text-xs">{fmtDT(x.created_at)}</Td><Td>{x.action}</Td><Td>{x.object_type} {x.object_id ?? ""}</Td><Td className="max-w-md text-xs text-mute">{JSON.stringify(x.details).slice(0, 160)}</Td></tr>)}</Table>)}
      </Card>
      <Drawer open={src !== null} onClose={() => setSrc(null)} title="Source detail">{sd.loading || !sd.data ? <Spinner /> : (
        <div className="space-y-3 text-sm"><div className="font-display text-lg">{sd.data.name}</div><div className="text-mute">{sd.data.source_type.replace("_", " ")} · author {sd.data.author ?? "unknown"}{sd.data.author_role && ` (${sd.data.author_role})`} · {fmtDT(sd.data.submitted_at)}</div>
          <div>Reliability <b>{sd.data.reliability}</b> <span className="text-mute">({sd.data.reliability_basis})</span></div>
          {sd.data.risk_flags.map((f: any, i: number) => <div key={i} className="rounded border border-bad/40 bg-bad/10 px-2 py-1 text-bad">{f.rule}: {f.description}</div>)}
          <blockquote className="whitespace-pre-wrap border-l-2 border-violet pl-3 text-mute">{sd.data.excerpt}</blockquote>
          <h3 className="font-medium">Memories from this source</h3><ul className="space-y-1">{sd.data.memories.map((m: any) => <li key={m.id}><button className="text-left text-violet" onClick={() => { setSrc(null); setMem(m.id); }}>{m.entity} · {m.attribute_label}: {m.value}</button> <StatusBadge s={m.status} /></li>)}{!sd.data.memories.length && <li className="text-mute">None stored</li>}</ul>
          <h3 className="font-medium">Decisions</h3>{sd.data.decisions.map((x: any) => <div key={x.id}><OutcomeBadge o={x.outcome} /> <span className="text-mute">{x.explanation}</span></div>)}</div>)}</Drawer>
      <MemoryDetail id={mem} onClose={() => setMem(null)} />
    </div>
  );
}
