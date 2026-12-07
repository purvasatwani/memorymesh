import React, { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { Badge, Btn, Card, ErrorBox, Spinner, Table, Td, useAsync } from "../ui";

export default function Evaluation() {
  const r = useAsync(() => api("/eval/report").catch(() => null), []);
  const [rep, setRep] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const data = rep ?? r.data;
  const run = async () => { setBusy(true); setErr(null); try { setRep(await api("/eval/run", { method: "POST", body: {} })); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } };
  if (r.loading) return <Spinner />;
  const m = data?.metrics;
  const chart = m ? [
    { name: "Extraction", mm: m.entity_extraction_accuracy.memorymesh_rules * 100, base: 0 },
    { name: "Duplicates (F1)", mm: m.duplicate_detection.memorymesh.f1 * 100, base: m.duplicate_detection.baseline_exact_text_match.f1 * 100 },
    { name: "Contradictions (F1)", mm: m.contradiction_detection.memorymesh.f1 * 100, base: m.contradiction_detection.baseline_store_retrieve.f1 * 100 },
    { name: "Decisions", mm: m.correct_memory_decision_rate.memorymesh * 100, base: m.correct_memory_decision_rate.baseline_always_append * 100 },
    { name: "Temporal retrieval", mm: m.temporal_retrieval_accuracy.memorymesh * 100, base: m.temporal_retrieval_accuracy.baseline_latest_value * 100 },
  ] : [];
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between"><h1 className="font-display text-2xl font-semibold">Evaluation</h1><Btn disabled={busy} onClick={run}>{busy ? "Running…" : "Re-run evaluation"}</Btn></div>
      {err && <ErrorBox msg={err} />}
      {!data ? <p className="text-mute">No report yet. Run the evaluation.</p> : <>
        <div className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm"><b>Read this first.</b> {data.caveats.join(" ")}</div>
        <Card title="MemoryMesh vs baseline (% , higher is better)"><div className="h-72"><ResponsiveContainer><BarChart data={chart}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="name" stroke="var(--mute)" fontSize={12} /><YAxis domain={[0, 100]} stroke="var(--mute)" /><Tooltip contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)" }} /><Legend />
          <Bar dataKey="mm" name="MemoryMesh" fill="var(--violet)" radius={[4, 4, 0, 0]} /><Bar dataKey="base" name="Baseline (store & retrieve)" fill="var(--mute)" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
          <p className="mt-2 text-xs text-mute">Extraction has no baseline (a store-and-retrieve system does not extract). Contradiction baseline detects nothing by design; a naive value-clash baseline scores precision {m.contradiction_detection.baseline_naive_value_clash.precision} / recall {m.contradiction_detection.baseline_naive_value_clash.recall}.</p></Card>
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="Details"><ul className="space-y-1.5 text-sm">
            <li>Extraction accuracy: <b>{m.entity_extraction_accuracy.memorymesh_rules}</b> (n={m.entity_extraction_accuracy.n})</li>
            <li>Duplicates P/R: <b>{m.duplicate_detection.memorymesh.precision}/{m.duplicate_detection.memorymesh.recall}</b> vs exact-text baseline {m.duplicate_detection.baseline_exact_text_match.precision}/{m.duplicate_detection.baseline_exact_text_match.recall} (n={m.duplicate_detection.n})</li>
            <li>Contradictions P/R: <b>{m.contradiction_detection.memorymesh.precision}/{m.contradiction_detection.memorymesh.recall}</b> (n={m.contradiction_detection.n})</li>
            <li>Decision correctness: <b>{m.correct_memory_decision_rate.memorymesh}</b> vs always-append {m.correct_memory_decision_rate.baseline_always_append} (n={m.correct_memory_decision_rate.n})</li>
            <li>Temporal retrieval: <b>{m.temporal_retrieval_accuracy.memorymesh}</b> vs latest-value {m.temporal_retrieval_accuracy.baseline_latest_value} (n={m.temporal_retrieval_accuracy.n})</li>
            <li>Provenance completeness: <b>{m.provenance_completeness.memorymesh}</b> over {m.provenance_completeness.n} memories</li>
            <li>Graph consistency: <Badge tone={m.knowledge_graph_consistency.ok ? "ok" : "bad"}>{m.knowledge_graph_consistency.ok ? "consistent" : "issues"}</Badge> ({m.knowledge_graph_consistency.nodes} nodes, {m.knowledge_graph_consistency.edges} edges)</li>
            <li>Impact analysis confirmed P/R: <b>{m.impact_analysis_correctness.confirmed.precision}/{m.impact_analysis_correctness.confirmed.recall}</b>, potential {m.impact_analysis_correctness.potential.precision}/{m.impact_analysis_correctness.potential.recall}</li>
            <li>Demo scenarios as expected: <b>{m.demo_scenarios_passed.passed}/{m.demo_scenarios_passed.total}</b></li>
            <li className="text-mute">Confidence calibration: {m.confidence_calibration.status}. {m.confidence_calibration.note}</li></ul></Card>
          <Card title="API response time (ms, in-process)"><Table head={["Endpoint", "p50", "p95"]}>{Object.entries(m.api_response_time_ms).filter(([k]) => !k.startsWith("_")).map(([k, v]: any) => <tr key={k} className="border-b border-line/60"><Td>{k}</Td><Td className="num">{v.p50}</Td><Td className="num">{v.p95}</Td></tr>)}</Table><p className="mt-2 text-xs text-mute">{m.api_response_time_ms._note}</p></Card>
        </div>
        <Card title={`Failed cases (${data.failures.length})`}>{data.failures.length ? <pre className="overflow-x-auto text-xs">{JSON.stringify(data.failures, null, 2)}</pre> : <p className="text-sm text-mute">None in this labelled set (it is small and was written alongside the rules, so this does not imply real-world perfection).</p>}</Card>
        <p className="text-xs text-mute">Generated {data.generated_at} · Python {data.environment.python} · {data.environment.database}</p></>}
    </div>
  );
}
