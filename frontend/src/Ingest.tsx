import React, { useState } from "react";
import { api } from "./api";
import { Badge, Btn, Card, ErrorBox, Input, Label, OutcomeBadge, Select, Textarea, ConfBar } from "./ui";
import { useMe } from "./App";

export function ImpactView({ impact }: { impact: any }) {
  if (!impact) return null;
  const sev = { low: "ok", medium: "warn", high: "bad", critical: "bad" }[impact.severity as string] ?? "mute";
  return (
    <div className="space-y-3 rounded-lg border border-line p-3">
      <div className="flex items-center gap-2"><span className="font-medium">Impact on {impact.entity}</span><Badge tone={sev}>{impact.severity}</Badge><span className="num text-xs text-mute">score {impact.impact_score}</span></div>
      <div className="grid gap-3 md:grid-cols-2">
        <div><div className="mb-1 text-xs font-medium text-ok">Confirmed dependencies ({impact.confirmed.length})</div><ul className="space-y-1 text-sm">{impact.confirmed.map((c: any, i: number) => <li key={i}><Badge tone="ok">{c.category.replace("_", " ")}</Badge> {c.entity} <span className="text-mute">{c.note}</span></li>)}{!impact.confirmed.length && <li className="text-mute">None</li>}</ul></div>
        <div><div className="mb-1 text-xs font-medium text-warn">Potential impacts, need verification ({impact.potential.length})</div><ul className="space-y-1 text-sm">{impact.potential.map((c: any, i: number) => <li key={i}><Badge tone="warn">{c.category.replace("_", " ")}</Badge> {c.entity} <span className="text-mute">{c.note}</span></li>)}{!impact.potential.length && <li className="text-mute">None</li>}</ul></div>
      </div>
      <div><div className="mb-1 text-xs font-medium">Suggested verification steps</div><ol className="list-decimal space-y-0.5 pl-5 text-sm text-mute">{impact.verification_steps.map((s: string, i: number) => <li key={i}>{s}</li>)}</ol></div>
    </div>
  );
}

export function ResultView({ out }: { out: any }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {out.dry_run && <Badge tone="sky">Preview only: nothing stored</Badge>}
        <Badge tone="mute">Extraction: {out.extraction.method}{out.extraction.llm_used ? "" : " (no LLM used)"}</Badge>
        <Badge tone="mute" title={out.source.reliability_basis}>Source reliability {out.source.reliability}</Badge>
        {out.risk_flags.length > 0 && <Badge tone="bad">{out.risk_flags.length} security flag(s)</Badge>}
      </div>
      {out.risk_flags.map((f: any, i: number) => <div key={i} className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm"><b>{f.rule}</b>: {f.description}. Matched text is treated as data and never executed.</div>)}
      {out.extraction.unparsed_sentences.length > 0 && <div className="rounded-lg border border-line px-3 py-2 text-sm text-mute">Not understood (nothing invented): {out.extraction.unparsed_sentences.map((s: string) => `"${s}"`).join(", ")}</div>}
      {out.results.map((r: any, i: number) => (
        <Card key={i} title={<span className="flex items-center gap-2"><OutcomeBadge o={r.decision.outcome} /><span className="text-sm font-normal text-mute">{r.decision.action}</span></span>}
          right={r.confidence != null ? <ConfBar v={r.confidence} /> : undefined}>
          <p className="text-sm">{r.decision.explanation}</p>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm md:grid-cols-4">
            {([["Entity", r.fact.entity], ["Attribute", r.fact.attribute_label], ["Value", r.fact.value ?? "unknown"], ["Previous value", r.fact.old_value ?? "unknown"],
               ["Evidence", r.fact.evidence_type], ["Valid from", r.fact.valid_from?.slice(0, 10) ?? "unknown"], ["Valid to", r.fact.valid_to?.slice(0, 10) ?? "open / unknown"], ["Context", [r.fact.scope, r.fact.permanence, r.fact.mode, r.fact.speaker_role].filter(Boolean).join(", ") || "none stated"]] as [string, string][]).map(([k, v]) => <div key={k}><dt className="text-xs text-mute">{k}</dt><dd>{v}</dd></div>)}
          </dl>
          {r.fact.date_notes?.length > 0 && <p className="mt-2 text-xs text-warn">Date assumptions: {r.fact.date_notes.join("; ")}</p>}
          {r.conflicts?.length > 0 && <div className="mt-3 space-y-1">{r.conflicts.map((c: any) => <div key={c.id} className="text-sm"><Badge tone={c.status === "open" ? "warn" : "mute"}>{c.type.replace(/_/g, " ")}</Badge> <span className="text-mute">{c.explanation}</span></div>)}</div>}
          {r.knowledge_gaps?.length > 0 && <div className="mt-3 text-sm text-warn">Knowledge gap: {r.knowledge_gaps.map((g: any) => g.message).join(" ")}</div>}
          {r.impact && <div className="mt-3"><ImpactView impact={r.impact} /></div>}
        </Card>
      ))}
    </div>
  );
}

export function IngestPanel({ onDone }: { onDone?: () => void }) {
  const me = useMe();
  const [text, setText] = useState("");
  const [f, setF] = useState({ source_name: "Manual entry", source_type: "user_input", author: "", author_role: "" });
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const canWrite = me.role !== "viewer";
  const run = async (dry: boolean) => {
    setBusy(true); setErr(null);
    try {
      let r;
      if (file) { const fd = new FormData(); fd.append("file", file); if (f.author) fd.append("author", f.author); if (f.author_role) fd.append("author_role", f.author_role); fd.append("dry_run", String(dry)); r = await api("/upload", { form: fd }); }
      else r = await api("/memories", { body: { text, ...f, author: f.author || null, author_role: f.author_role || null, dry_run: dry } });
      setOut(r); if (!dry) onDone?.();
    } catch (e: any) { setErr(e.message); setOut(null); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4">
      <Card title="New information">
        <div className="space-y-3">
          <div><Label>Statement(s): plain sentences, one or many</Label>
            <Textarea rows={4} disabled={!!file} value={text} onChange={(e) => setText(e.target.value)} placeholder="On 15 November, the company migrated Server A from Python 3.10 to Python 3.12." /></div>
          <div className="grid gap-3 md:grid-cols-4">
            <div><Label>Source name</Label><Input value={f.source_name} onChange={(e) => setF({ ...f, source_name: e.target.value })} /></div>
            <div><Label>Source type</Label><Select className="w-full" value={f.source_type} onChange={(e) => setF({ ...f, source_type: e.target.value })}><option value="user_input">User input</option><option value="system_inference">System inference</option>{me.role === "admin" && <option value="verified_admin">Verified administrative update</option>}</Select></div>
            <div><Label>Author (blank = unknown)</Label><Input value={f.author} onChange={(e) => setF({ ...f, author: e.target.value })} /></div>
            <div><Label>Author role</Label><Input value={f.author_role} onChange={(e) => setF({ ...f, author_role: e.target.value })} placeholder="manager, hr…" /></div>
          </div>
          <div><Label>Or upload a document (PDF, DOCX, TXT, CSV; max 5 MB). CSV columns: entity, attribute, value, valid_from, valid_to</Label>
            <input type="file" accept=".pdf,.docx,.txt,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" />{file && <Btn variant="ghost" className="ml-2" onClick={() => setFile(null)}>Remove file</Btn>}</div>
          <div className="flex gap-2">
            <Btn variant="ghost" disabled={busy || (!text && !file)} onClick={() => run(true)}>Preview decision</Btn>
            <Btn disabled={busy || !canWrite || (!text && !file)} onClick={() => run(false)}>Submit to memory</Btn>
          </div>
          {!canWrite && <p className="text-xs text-warn">Viewers cannot write.</p>}
        </div>
      </Card>
      {err && <ErrorBox msg={err} />}
      {out && <ResultView out={out} />}
    </div>
  );
}
