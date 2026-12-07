import React, { useState } from "react";
import { api } from "../api";
import { ImpactView, ResultView } from "../Ingest";
import { Btn, Card, ErrorBox, Input, Label, Select, Spinner, useAsync } from "../ui";

export default function Impact() {
  const ents = useAsync(() => api("/entities"), []);
  const [stmt, setStmt] = useState("Project X has been discontinued.");
  const [eid, setEid] = useState("");
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async (body: any) => { setBusy(true); setErr(null); try { setOut(await api("/impact/analyze", { body })); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } };
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Impact Analysis</h1>
      <p className="max-w-3xl text-mute">Before accepting a consequential update, see what depends on it. <b>Confirmed</b> impacts come from explicit relationships in memory; <b>potential</b> impacts are inferred (indirect links, downstream resources, name mentions) and need verification.</p>
      <Card title="Proposed update">
        <Label>Statement (previewed, nothing is stored)</Label>
        <div className="flex gap-2"><Input value={stmt} onChange={(e) => setStmt(e.target.value)} /><Btn disabled={busy || !stmt} onClick={() => go({ statement: stmt })}>Analyze</Btn></div>
        <div className="mt-4 flex items-end gap-2"><div><Label>Or inspect an entity's dependencies</Label><Select value={eid} onChange={(e) => setEid(e.target.value)}><option value="">Choose entity…</option>{ents.data?.map((e: any) => <option key={e.id} value={e.id}>{e.name}</option>)}</Select></div><Btn variant="ghost" disabled={!eid || busy} onClick={() => go({ entity_id: Number(eid) })}>Show dependencies</Btn></div>
      </Card>
      {busy && <Spinner />}{err && <ErrorBox msg={err} />}
      {out?.preview && <Card title="What the memory engine would do"><ResultView out={out.preview} /></Card>}
      {out && (out.impact ? <ImpactView impact={out.impact} /> : <p className="text-mute">No known entity matched, so no dependency impact can be computed.</p>)}
    </div>
  );
}
