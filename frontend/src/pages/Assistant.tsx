import React, { useRef, useState } from "react";
import { api } from "../api";
import { Badge, Btn, Collapsible, ConfBar, Input, StatusBadge } from "../ui";

const SUGGEST = ["Which Python version does Server A currently use?", "Which version did Server A use in January?", "Who manages Project X?", "What is the status of Project X?", "Where does Employee A work?", "Who approved the architecture migration?", "Which company policies are outdated?", "Which employee records contain unresolved conflicts?", "What changed in the last 30 days?", "Which facts have low confidence?", "Who is the CEO?"];

function Answer({ a, onFollow }: { a: any; onFollow: (ids: number[]) => void }) {
  return (
    <div className="space-y-3 rounded-xl border border-line bg-surface p-4 shadow-card">
      <div className="flex flex-wrap gap-2"><Badge tone="violet">{a.intent.replace("_", " ")}</Badge>{a.status && <Badge tone={a.status.includes("pending") ? "warn" : "sky"}>{a.status.replace(/_/g, " ")}</Badge>}<Badge>LLM used: {a.llm_used ? "yes" : "no (rule-based retrieval)"}</Badge></div>
      <p className="whitespace-pre-wrap">{a.answer}</p>
      {a.as_of.assumptions.map((s: string) => <p key={s} className="text-xs text-warn">{s}</p>)}
      {a.missing_information.length > 0 && <div className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm">Missing information: {a.missing_information.map((m: any) => (typeof m === "string" ? m : m.action)).join("; ")}</div>}
      {a.contradictions.length > 0 && <div className="text-sm">{a.contradictions.map((c: any) => <div key={c.id}><Badge tone={c.status === "open" ? "warn" : "mute"}>{c.type.replace(/_/g, " ")}</Badge> <span className="text-mute">{c.explanation}</span></div>)}</div>}
      {a.supporting_memories.length > 0 && <Collapsible title={`Supporting memories (${a.supporting_memories.length})`}><ul className="space-y-2 text-sm">{a.supporting_memories.slice(0, 12).map((m: any) => <li key={m.id} className="flex flex-wrap items-center gap-2"><span className="num text-xs text-mute">#{m.id}</span>{m.entity} · {m.attribute_label}: <b>{m.value}</b><StatusBadge s={m.status} /><ConfBar v={m.confidence} /><span className="text-xs text-mute">valid {m.effective_start?.slice(0, 10)} → {m.valid_to?.slice(0, 10) ?? "open"}</span></li>)}</ul></Collapsible>}
      {a.sources.length > 0 && <Collapsible title={`Source references (${a.sources.length})`}><ul className="space-y-1 text-sm">{a.sources.map((s: any) => <li key={s.id}>{s.name} <span className="text-mute">· {s.source_type.replace("_", " ")} · {s.author ?? "author unknown"} · reliability {s.reliability} · {s.verification_status}</span></li>)}</ul></Collapsible>}
      {a.confidence_explanation.length > 0 && <Collapsible title="Confidence explanation"><ul className="list-disc space-y-0.5 pl-5 text-sm text-mute">{a.confidence_explanation.map((s: string, i: number) => <li key={i}>{s}</li>)}</ul></Collapsible>}
      {a.supporting_memories.length > 0 && <Btn variant="ghost" onClick={() => onFollow(a.supporting_memories.map((m: any) => m.id))}>What is the source of this information?</Btn>}
    </div>
  );
}

export default function Assistant() {
  const [log, setLog] = useState<{ q: string; a?: any; err?: string }[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const ask = async (question: string, ids?: number[]) => {
    if (!question.trim()) return; setBusy(true); setQ("");
    setLog((l) => [...l, { q: question }]);
    try { const a = await api("/query", { body: { question, context_memory_ids: ids } }); setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, a } : x))); }
    catch (e: any) { setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, err: e.message } : x))); }
    finally { setBusy(false); setTimeout(() => end.current?.scrollIntoView({ behavior: "smooth" }), 50); }
  };
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="font-display text-2xl font-semibold">AI Memory Assistant</h1>
      <p className="text-mute">Answers come only from stored memories, with sources and conflicts attached. If the evidence is missing it says so instead of guessing.</p>
      <div className="flex flex-wrap gap-2">{SUGGEST.map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border border-line bg-surface2 px-3 py-1 text-xs text-mute hover:border-violet hover:text-ink">{s}</button>)}</div>
      <div className="space-y-4">{log.map((e, i) => <div key={i} className="space-y-2"><div className="ml-auto w-fit max-w-[85%] rounded-xl bg-violet/20 px-3 py-2">{e.q}</div>{e.a ? <Answer a={e.a} onFollow={(ids) => ask("What is the source of this information?", ids)} /> : e.err ? <div className="text-bad">{e.err}</div> : <div className="text-mute">Searching memory…</div>}</div>)}<div ref={end} /></div>
      <form className="sticky bottom-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about entities, time, sources, conflicts…" aria-label="Question" /><Btn disabled={busy}>Ask</Btn></form>
    </div>
  );
}
