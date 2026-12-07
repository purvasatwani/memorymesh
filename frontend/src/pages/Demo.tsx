import React, { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { IngestPanel, ImpactView } from "../Ingest";
import { Badge, Btn, Card, ErrorBox, OutcomeBadge, Spinner, useAsync } from "../ui";
import { useMe } from "../App";

export default function DemoPage() {
  const me = useMe();
  const sc = useAsync(() => api("/demo/scenarios"), []);
  const [rep, setRep] = useState<Record<number, any>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (key: string, fn: () => Promise<any>) => { setBusy(key); setErr(null); setMsg(null); try { await fn(); } catch (e: any) { setErr(e.message); } finally { setBusy(null); } };
  const runIds = (ids?: number[]) => run(ids ? `s${ids[0]}` : "all", async () => { const r = await api("/demo/run", { body: { ids } }); setRep((p) => ({ ...p, ...Object.fromEntries(r.map((x: any) => [x.id, x])) })); setMsg(`${r.filter((x: any) => x.passed).length}/${r.length} scenario(s) behaved as expected.`); });
  if (!me.is_demo) return <div className="space-y-3"><h1 className="font-display text-2xl font-semibold">Demo</h1><p className="text-mute">Demo controls are only available in a sandbox organisation (they reset data). Sign out and choose "Try the demo".</p></div>;
  return (
    <div className="space-y-5">
      <h1 className="font-display text-2xl font-semibold">Interactive demo</h1>
      <p className="max-w-3xl text-mute">A sandbox pre-loaded with an enterprise dataset. Each scenario feeds intentionally conflicting statements through the real decision engine and compares the actual outcome with the expected one. Back-dated timestamps are simulated so the Time Machine has history.</p>
      <div className="flex flex-wrap gap-2">
        <Btn disabled={!!busy} onClick={() => run("load", async () => { const r = await api("/demo/load", { method: "POST", body: {} }); setMsg(r.note ?? `Loaded ${r.loaded} base statements.`); })}>Load sample dataset</Btn>
        <Btn disabled={!!busy} onClick={() => runIds()}>Run all scenarios</Btn>
        <Btn variant="danger" disabled={!!busy} onClick={() => run("reset", async () => { await api("/demo/reset", { method: "POST", body: {} }); setRep({}); setMsg("Demo reset to the base dataset."); })}>Reset demo</Btn>
        <Link to="/audit" className="rounded-lg border border-line bg-surface2 px-3 py-1.5 text-sm hover:border-violet">View memory decisions</Link>
        <Link to="/time-machine" className="rounded-lg border border-line bg-surface2 px-3 py-1.5 text-sm hover:border-violet">Open Time Machine</Link>
      </div>
      {busy && <Spinner label="Running through the decision engine" />}{msg && <p className="text-ok">{msg}</p>}{err && <ErrorBox msg={err} />}
      <div className="grid gap-4 xl:grid-cols-2">
        {sc.data?.map((s: any) => { const r = rep[s.id]; return (
          <Card key={s.id} title={<span className="flex items-center gap-2">{s.id}. {s.title}{r && <Badge tone={r.passed ? "ok" : "bad"}>{r.passed ? "behaved as expected" : "UNEXPECTED"}</Badge>}</span>} right={<Btn variant="ghost" disabled={!!busy} onClick={() => runIds([s.id])}>Run</Btn>}>
            <p className="mb-3 text-sm text-mute">{s.description}</p>
            <ol className="space-y-3 text-sm">{s.steps.map((st: any, i: number) => { const x = r?.steps[i]; return (
              <li key={i}><div>“{st.text}”</div><div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-mute">expected <OutcomeBadge o={st.expected} />{x && <>→ actual <OutcomeBadge o={x.actual} /><span>{x.action}</span>{x.confidence != null && <span>confidence {Math.round(x.confidence)}</span>}<Badge tone={x.passed ? "ok" : "bad"}>{x.passed ? "pass" : "fail"}</Badge></>}</div>
                {x && <p className="mt-1 text-xs text-mute">{x.explanation}</p>}{x?.risk_flags?.length > 0 && <p className="text-xs text-bad">Security flags: {x.risk_flags.map((f: any) => f.rule).join(", ")} (instruction not executed)</p>}
                {x?.knowledge_gaps?.length > 0 && <p className="text-xs text-warn">{x.knowledge_gaps[0].message}</p>}{x?.impact && <div className="mt-2"><ImpactView impact={x.impact} /></div>}</li>); })}</ol>
            {r?.checks.map((c: any) => <p key={c.check} className="mt-2 text-xs"><Badge tone={c.passed ? "ok" : "bad"}>{c.passed ? "pass" : "fail"}</Badge> {c.check}</p>)}
          </Card>); })}
      </div>
      <div><h2 className="mb-3 font-display text-lg font-semibold">Introduce new information</h2><IngestPanel /></div>
    </div>
  );
}
