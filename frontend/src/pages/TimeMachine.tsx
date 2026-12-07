import React, { useMemo, useState } from "react";
import { api, fmtDate } from "../api";
import GraphView from "../GraphView";
import { Badge, Btn, Card, ConfBar, Empty, ErrorBox, Spinner, StatusBadge, Table, Td, useAsync } from "../ui";

const DAY = 86400000;
const iso = (t: number) => new Date(t).toISOString().slice(0, 19);

export default function TimeMachine() {
  const tl = useAsync(() => api("/timemachine/timeline"), []);
  const [mode, setMode] = useState<"valid" | "known">("valid");
  const [t, setT] = useState<number | null>(null);
  const [cmp, setCmp] = useState<number | null>(null);
  const min = tl.data?.min ? new Date(tl.data.min).getTime() - 7 * DAY : Date.now() - 365 * DAY;
  const max = Date.now();
  const cur = t ?? max;
  const snap = useAsync(() => api("/timemachine/snapshot", { params: mode === "valid" ? { valid_at: iso(cur) } : { valid_at: iso(cur), known_at: iso(cur) } }), [cur, mode]);
  const diff = useAsync(() => (cmp ? api("/timemachine/compare", { params: { from_at: iso(Math.min(cmp, cur)), to_at: iso(Math.max(cmp, cur)), mode } }) : Promise.resolve(null)), [cmp, cur, mode]);
  const ticks = useMemo(() => (tl.data?.events ?? []).filter((e: any) => e.kind === "valid_from"), [tl.data]);
  const near = (tl.data?.events ?? []).filter((e: any) => Math.abs(new Date(e.date).getTime() - cur) < 45 * DAY && e.kind !== "recorded").slice(0, 12);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Memory Time Machine</h1>
      <p className="max-w-3xl text-mute">Travel to any date and see the memory and graph as they were. <b>Valid time</b> shows what was true in the world (using everything known today); <b>Transaction time</b> shows what the system itself believed on that date, before later corrections arrived.</p>
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <Btn variant={mode === "valid" ? "primary" : "ghost"} onClick={() => setMode("valid")}>What was true</Btn>
          <Btn variant={mode === "known" ? "primary" : "ghost"} onClick={() => setMode("known")}>What we knew</Btn>
          <input type="date" value={new Date(cur).toISOString().slice(0, 10)} min={new Date(min).toISOString().slice(0, 10)} max={new Date(max).toISOString().slice(0, 10)} onChange={(e) => e.target.value && setT(new Date(e.target.value + "T23:59:59").getTime())} className="rounded-lg border border-line bg-bg px-3 py-1.5 text-sm" aria-label="Date" />
          <Btn variant="ghost" onClick={() => setT(null)}>Today</Btn>
          <Btn variant="ghost" onClick={() => setCmp(cmp ? null : cur)}>{cmp ? `Comparing with ${fmtDate(iso(cmp))} (clear)` : "Pin this date to compare"}</Btn>
        </div>
        <div className="relative mt-5">
          <input type="range" min={min} max={max} step={DAY} value={cur} onChange={(e) => setT(Number(e.target.value))} className="w-full accent-[var(--violet)]" aria-label="Timeline" />
          <div className="relative h-4">{ticks.map((e: any, i: number) => <span key={i} title={`${fmtDate(e.date)} ${e.label}`} className="absolute top-0 h-3 w-0.5 bg-sky/70" style={{ left: `${((new Date(e.date).getTime() - min) / (max - min)) * 100}%` }} />)}</div>
          <div className="flex justify-between text-xs text-mute"><span>{fmtDate(iso(min))}</span><span className="font-medium text-ink">{fmtDate(iso(cur))}</span><span>today</span></div>
        </div>
      </Card>
      {cmp && <Card title="Before and after">{diff.loading ? <Spinner /> : diff.data && (<div className="space-y-2 text-sm"><div className="text-mute">{diff.data.summary}</div>
        {diff.data.changed.map((c: any, i: number) => <div key={i}><Badge tone="violet">changed</Badge> {c.explanation}</div>)}
        {diff.data.added.map((m: any) => <div key={m.id}><Badge tone="ok">added</Badge> {m.entity} · {m.attribute_label}: {m.value}</div>)}
        {diff.data.removed.map((m: any) => <div key={m.id}><Badge tone="mute">ended</Badge> {m.entity} · {m.attribute_label}: {m.value}</div>)}</div>)}</Card>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`Memory state on ${fmtDate(iso(cur))} (${mode === "valid" ? "valid time" : "transaction time"})`}>
          {snap.loading ? <Spinner /> : snap.error ? <ErrorBox msg={snap.error} /> : !snap.data.memories.length ? <Empty>No memories were valid/known on this date.</Empty> : (
            <Table head={["Entity", "Attribute", "Value", "Conf.", "Valid"]}>{snap.data.memories.map((m: any) => <tr key={m.id} className="border-b border-line/60"><Td>{m.entity}</Td><Td>{m.attribute_label}{m.scope && <div className="text-xs text-mute">{m.scope}</div>}</Td><Td>{m.value}</Td><Td><ConfBar v={m.confidence} /></Td><Td className="num text-xs">{fmtDate(m.effective_start)} → {m.valid_to ? fmtDate(m.valid_to) : "open"}</Td></tr>)}</Table>)}
        </Card>
        <Card title="Historical graph">{snap.loading ? <Spinner /> : snap.data?.graph.nodes.length ? <GraphView data={snap.data.graph} height={380} /> : <Empty>Empty graph on this date.</Empty>}</Card>
      </div>
      <Card title="Changes around this date (±45 days)"><ul className="space-y-1 text-sm">{near.map((e: any, i: number) => <li key={i}><span className="num text-xs text-mute">{fmtDate(e.date)}</span> <Badge tone={e.kind === "valid_to" ? "mute" : "sky"}>{e.kind === "valid_to" ? "ended" : "began"}</Badge> {e.label}</li>)}{!near.length && <li className="text-mute">No changes in this window.</li>}</ul></Card>
    </div>
  );
}
