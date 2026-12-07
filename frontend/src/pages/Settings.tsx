import React, { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, Btn, Card, ErrorBox, Input, Label, Select, Spinner, Table, Td, useAsync } from "../ui";
import { useMe } from "../App";

const NUM: [string, string][] = [["trust_threshold", "Trust threshold (sources below need review for sensitive attributes)"], ["replace_margin", "Replace margin (explicit updates)"], ["strong_source_gap", "Strong-source gap"], ["reject_below", "Reject below (weak source reliability)"], ["reject_gap", "Reject gap"]];

export default function SettingsPage() {
  const me = useMe();
  const s = useAsync(() => api("/settings"), []);
  const u = useAsync(() => (me.role === "admin" ? api("/users") : Promise.resolve([])), []);
  const [f, setF] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [nu, setNu] = useState({ email: "", password: "", role: "analyst" });
  useEffect(() => { if (s.data) setF({ org_name: s.data.org_name, ...s.data.settings, sensitive_attributes: s.data.settings.sensitive_attributes.join(", ") }); }, [s.data]);
  if (s.loading || !f) return <Spinner />;
  const admin = me.role === "admin";
  const save = async () => {
    setErr(null); setMsg(null);
    try {
      const settings: any = { low_confidence_threshold: Number(f.low_confidence_threshold), sensitive_attributes: f.sensitive_attributes.split(",").map((x: string) => x.trim()).filter(Boolean),
        lifecycle: { ...f.lifecycle, time_sensitive_ttl_days: Number(f.lifecycle.time_sensitive_ttl_days) }, retention: { ...f.retention, rejected_days: Number(f.retention.rejected_days) } };
      NUM.forEach(([k]) => (settings[k] = Number(f[k])));
      await api("/settings", { method: "PUT", body: { org_name: f.org_name, settings } }); setMsg("Saved."); s.reload();
    } catch (e: any) { setErr(e.message); }
  };
  const download = async () => { const d = await api("/export"); const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" })); a.download = "memorymesh-export.json"; a.click(); };
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Settings</h1>
      {!admin && <p className="text-warn">Read-only: only admins can change settings.</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="LLM provider">
          <p className="text-sm">Active: <Badge tone={s.data.llm.available ? "ok" : "mute"}>{s.data.llm.active}</Badge> {s.data.llm.available ? `(model ${s.data.llm.model})` : "(none: deterministic rule engine in use)"}</p>
          <p className="mt-2 text-xs text-mute">Configured on the server with LLM_PROVIDER and ANTHROPIC_API_KEY environment variables; keys are never stored or shown here. The memory engine works fully without an LLM.</p>
          <p className="mt-2 text-xs text-mute">Embedding backend: {s.data.embeddings.backend}</p>
        </Card>
        <Card title="Organisation & lifecycle">
          <div className="space-y-3"><div><Label>Organisation name</Label><Input disabled={!admin} value={f.org_name} onChange={(e) => setF({ ...f, org_name: e.target.value })} /></div>
            <div><Label>Time-sensitive facts flagged as "validity uncertain" after (days, never auto-expired)</Label><Input type="number" disabled={!admin} value={f.lifecycle.time_sensitive_ttl_days} onChange={(e) => setF({ ...f, lifecycle: { ...f.lifecycle, time_sensitive_ttl_days: e.target.value } })} /></div>
            <div><Label>Delete rejected memories after (days)</Label><Input type="number" disabled={!admin} value={f.retention.rejected_days} onChange={(e) => setF({ ...f, retention: { ...f.retention, rejected_days: e.target.value } })} /></div>
            <div><Label>Audit retention after deletion</Label><Select className="w-full" disabled={!admin} value={f.retention.audit} onChange={(e) => setF({ ...f, retention: { ...f.retention, audit: e.target.value } })}><option value="metadata_only">Metadata only (ids, action, time)</option><option value="full">Metadata + attribute name</option></Select></div>
            {admin && <Btn variant="ghost" onClick={async () => { const r = await api("/lifecycle/run", { method: "POST", body: {} }); setMsg("Lifecycle pass: " + JSON.stringify(r)); }}>Run lifecycle pass now</Btn>}</div>
        </Card>
        <Card title="Confidence & decision thresholds" className="lg:col-span-2">
          <div className="grid gap-3 md:grid-cols-3">{NUM.map(([k, l]) => <div key={k}><Label>{l}</Label><Input type="number" step="0.05" min="0" max="1" disabled={!admin} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></div>)}
            <div><Label>Low-confidence threshold (0-100)</Label><Input type="number" disabled={!admin} value={f.low_confidence_threshold} onChange={(e) => setF({ ...f, low_confidence_threshold: e.target.value })} /></div>
            <div className="md:col-span-2"><Label>Sensitive attributes (comma separated; need a trusted source or review)</Label><Input disabled={!admin} value={f.sensitive_attributes} onChange={(e) => setF({ ...f, sensitive_attributes: e.target.value })} /></div></div>
          {admin && <div className="mt-4 flex items-center gap-3"><Btn onClick={save}>Save settings</Btn>{msg && <span className="text-sm text-ok">{msg}</span>}</div>}{err && <ErrorBox msg={err} />}
        </Card>
        {admin && <Card title="User management" className="lg:col-span-2">
          <Table head={["Email", "Role", ""]}>{u.data?.map((x: any) => <tr key={x.id} className="border-b border-line/60"><Td>{x.email}</Td><Td><Select value={x.role} onChange={async (e) => { await api(`/users/${x.id}`, { method: "PATCH", body: { role: e.target.value } }).catch((er) => alert(er.message)); u.reload(); }}>{["admin", "analyst", "viewer"].map((r) => <option key={r}>{r}</option>)}</Select></Td><Td>{x.id !== me.id && <Btn variant="danger" onClick={async () => { if (confirm("Remove user?")) { await api(`/users/${x.id}`, { method: "DELETE" }); u.reload(); } }}>Remove</Btn>}</Td></tr>)}</Table>
          <form className="mt-3 flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); try { await api("/users", { body: nu }); setNu({ email: "", password: "", role: "analyst" }); u.reload(); } catch (er: any) { setErr(er.message); } }}>
            <Input className="max-w-xs" type="email" required placeholder="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /><Input className="max-w-xs" type="password" required minLength={8} placeholder="password (8+)" value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} />
            <Select value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value })}>{["admin", "analyst", "viewer"].map((r) => <option key={r}>{r}</option>)}</Select><Btn>Add user</Btn></form>
        </Card>}
        {admin && <Card title="Data export & deletion" className="lg:col-span-2"><div className="flex flex-wrap gap-2"><Btn variant="ghost" onClick={download}>Export all data (JSON)</Btn>
          <Btn variant="danger" onClick={async () => { if (prompt('Type DELETE to permanently remove all memories, sources and entities') === "DELETE") { await api("/org/data", { method: "DELETE", params: { confirm: true } }); location.reload(); } }}>Delete all organisation data</Btn></div>
          <p className="mt-2 text-xs text-mute">Deleting removes memories, versions, relationships, conflicts and source text everywhere (graph is rebuilt from the database). Only audit metadata allowed by the retention policy is kept.</p></Card>}
      </div>
    </div>
  );
}
