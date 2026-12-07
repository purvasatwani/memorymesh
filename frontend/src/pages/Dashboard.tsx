import React from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from "recharts";
import { api, fmtDT } from "../api";
import { Card, Empty, ErrorBox, OutcomeBadge, Spinner, Stat, useAsync } from "../ui";

export default function Dashboard() {
  const { data: d, error, loading } = useAsync(() => api("/dashboard"), []);
  const gaps = useAsync(() => api("/gaps"), []);
  if (loading) return <Spinner />;
  if (error || !d) return <ErrorBox msg={error ?? "Failed"} />;
  const chart = [["Active", d.active, "var(--ok)"], ["Historical", d.historical, "var(--mute)"], ["Pending", d.pending, "var(--warn)"], ["Rejected", d.rejected, "var(--bad)"]].map(([name, v, c]) => ({ name, v, c }));
  const h = d.knowledge_health;
  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-semibold">Dashboard</h1>
      {d.total_memories === 0 && <Empty>No memories yet. <Link className="text-violet underline" to="/add">Add information</Link> or <Link className="text-violet underline" to="/demo">load the demo dataset</Link>.</Empty>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Total memories" value={d.total_memories} /><Stat label="Active" value={d.active} tone="text-ok" /><Stat label="Historical" value={d.historical} />
        <Stat label="Unresolved conflicts" value={d.unresolved_conflicts} tone={d.unresolved_conflicts ? "text-warn" : ""} />
        <Stat label="Pending verifications" value={d.pending_verifications} tone={d.pending_verifications ? "text-warn" : ""} /><Stat label="Low-confidence" value={d.low_confidence} />
        <Stat label="Knowledge gaps" value={d.knowledge_gaps} /><Stat label="Mean active confidence" value={d.mean_active_confidence} hint="Heuristic score, not a probability" />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Knowledge health" className="lg:col-span-1">
          <div className="num font-display text-5xl font-semibold text-violet">{h.score ?? "–"}<span className="text-lg text-mute"> / 100</span></div>
          <p className="mt-3 text-xs text-mute">{h.formula}</p>
          <dl className="mt-3 space-y-1 text-sm">{Object.entries(h.penalties).map(([k, v]) => <div key={k} className="flex justify-between"><dt className="text-mute">Penalty: {k.replace("_", " ")}</dt><dd className="num">−{v as number}</dd></div>)}</dl>
        </Card>
        <Card title="Memory states" className="lg:col-span-2">
          <div className="h-48"><ResponsiveContainer><BarChart data={chart}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="name" stroke="var(--mute)" /><YAxis allowDecimals={false} stroke="var(--mute)" />
            <Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", color: "var(--ink)" }} /><Bar dataKey="v" radius={[4, 4, 0, 0]}>{chart.map((c, i) => <Cell key={i} fill={c.c as string} />)}</Bar></BarChart></ResponsiveContainer></div>
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Recent memory decisions" right={<Link to="/audit" className="text-xs text-violet">All decisions</Link>}>
          <ul className="space-y-3">{d.recent_decisions.map((r: any) => <li key={r.id} className="text-sm"><div className="flex items-center gap-2"><OutcomeBadge o={r.outcome} /><span className="text-xs text-mute">{r.action} · {fmtDT(r.created_at)}</span></div><div className="mt-1 text-mute">{r.statement}</div></li>)}{!d.recent_decisions.length && <Empty>Nothing yet</Empty>}</ul>
        </Card>
        <Card title="Knowledge gaps" right={<Link to="/assistant" className="text-xs text-violet">Ask the assistant</Link>}>
          {gaps.loading ? <Spinner /> : <ul className="space-y-2 text-sm">{(gaps.data ?? []).slice(0, 6).map((g: any, i: number) => <li key={i}><div>{g.message}</div><div className="text-xs text-violet">Action: {g.action}</div></li>)}{!(gaps.data ?? []).length && <Empty>No gaps against the expected schema</Empty>}</ul>}
        </Card>
      </div>
    </div>
  );
}
