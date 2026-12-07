import React, { useState } from "react";
import { api, fmtDate } from "../api";
import { ImpactView } from "../Ingest";
import { Badge, Btn, Card, ConfBar, Empty, ErrorBox, Input, Spinner, StatusBadge, useAsync } from "../ui";
import { useMe } from "../App";

const SEV: Record<string, string> = { low: "mute", medium: "warn", high: "bad" };

function Side({ title, m }: { title: string; m: any }) {
  if (!m) return null;
  return (
    <div className="rounded-lg border border-line p-3">
      <div className="mb-1 text-xs text-mute">{title}</div>
      <div className="font-display text-lg">{m.value}</div>
      <div className="mt-1 flex items-center gap-2"><StatusBadge s={m.status} /><ConfBar v={m.confidence} /></div>
      <dl className="mt-2 space-y-0.5 text-xs text-mute">
        <div>Source: {m.source_name} ({m.source_type?.replace("_", " ")}, reliability {m.source_reliability})</div>
        <div>Context: {[m.scope, m.permanence, m.mode, m.speaker_role && `per ${m.speaker_role}`].filter(Boolean).join(", ") || "none stated"}</div>
        <div>Valid from {fmtDate(m.effective_start)} · evidence: {m.evidence_type.replace("_", " ")}</div>
      </dl>
    </div>
  );
}

function Item({ c, onDone }: { c: any; onDone: () => void }) {
  const me = useMe();
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async (action: string) => { setBusy(true); setErr(null); try { await api(`/conflicts/${c.id}/resolve`, { body: { action, note } }); onDone(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } };
  const vr = c.verification_request;
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{c.existing?.entity}: {c.existing?.attribute_label}<Badge tone={SEV[c.severity] ?? "mute"}>{c.type.replace(/_/g, " ")}</Badge><Badge tone={SEV[c.severity] ?? "mute"}>{c.severity}</Badge><StatusBadge s={c.status} /></span>}>
      <p className="mb-3 text-sm">{c.explanation}</p>
      <div className="grid gap-3 md:grid-cols-2"><Side title="Existing memory" m={c.existing} /><Side title="Incoming" m={c.incoming} /></div>
      {c.incoming?.risk_flags?.length > 0 && <p className="mt-3 text-sm text-bad">Security flags: {c.incoming.risk_flags.map((f: any) => `${f.rule} ${f.description}`).join("; ")}</p>}
      {vr && <p className="mt-3 text-sm text-mute"><b className="text-ink">Why review:</b> {vr.reason}</p>}
      {vr?.impact && <div className="mt-3"><ImpactView impact={vr.impact} /></div>}
      <p className="mt-3 text-sm"><span className="text-mute">Recommended resolution:</span> <b>{c.recommended_resolution.replace("_", " ") || "none"}</b>{c.status !== "open" && c.resolution && <span className="text-mute"> · resolved as {c.resolution}</span>}</p>
      {c.actionable && me.role !== "viewer" && (
        <div className="mt-4 space-y-2 border-t border-line pt-3">
          <Input placeholder="Reviewer note (optional)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Reviewer note" />
          <div className="flex flex-wrap gap-2"><Btn variant="ok" disabled={busy} onClick={() => go("approve")}>Approve incoming</Btn><Btn variant="danger" disabled={busy} onClick={() => go("reject")}>Reject incoming</Btn>
            <Btn variant="ghost" disabled={busy} onClick={() => go("coexist")}>Both valid (coexist)</Btn><Btn variant="ghost" disabled={busy} onClick={() => go("request_verification")}>Request verification</Btn></div>
          {err && <ErrorBox msg={err} />}{vr?.status === "awaiting_evidence" && <p className="text-xs text-warn">Awaiting evidence: {vr.note}</p>}
        </div>)}
    </Card>
  );
}

export default function Conflicts() {
  const [tab, setTab] = useState("open");
  const { data, loading, error, reload } = useAsync(() => api("/conflicts", { params: { status: tab } }), [tab]);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-semibold">Conflict Centre</h1>
      <p className="max-w-3xl text-mute">Open items need a human. Resolved items show how the engine handled updates, corrections, context differences and different perspectives on its own.</p>
      <div className="flex gap-2">{[["open", "Needs review"], ["resolved", "Handled automatically / resolved"], ["all", "All"]].map(([k, l]) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setTab(k)}>{l}</Btn>)}</div>
      {loading ? <Spinner /> : error ? <ErrorBox msg={error} /> : !data?.length ? <Empty>Nothing here. Use the Demo page to generate conflicts.</Empty> : <div className="space-y-4">{data.map((c: any) => <Item key={c.id} c={c} onDone={reload} />)}</div>}
    </div>
  );
}
