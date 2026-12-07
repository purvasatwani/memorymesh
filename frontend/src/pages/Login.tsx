import React, { useState } from "react";
import { api } from "../api";
import { Btn, ErrorBox, Input, Label } from "../ui";

export default function Login({ onAuth }: { onAuth: (t: string, u: any) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [f, setF] = useState({ email: "", password: "", org_name: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<any>) => { setBusy(true); setErr(null); try { const r = await fn(); onAuth(r.token, r.user); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } };
  return (
    <div className="mx-auto grid min-h-full max-w-5xl items-center gap-10 p-6 md:grid-cols-2">
      <div>
        <h1 className="font-display text-4xl font-bold leading-tight">MemoryMesh <span className="text-violet">X</span></h1>
        <p className="mt-3 text-lg text-mute">An AI that remembers, questions, verifies and evolves its knowledge.</p>
        <ul className="mt-6 space-y-2 text-sm text-mute">
          <li>New facts are weighed against what is already known, not just appended.</li>
          <li>Every memory keeps its source, confidence and the time it was true.</li>
          <li>Doubtful or high-impact changes wait for a human.</li>
        </ul>
        <Btn className="mt-8 px-5 py-2.5" disabled={busy} onClick={() => run(() => api("/demo/session", { method: "POST", body: {} }))}>Try the demo (no sign-up)</Btn>
        <p className="mt-2 text-xs text-mute">Opens a private sandbox organisation with sample conflicting data.</p>
      </div>
      <div className="rounded-xl border border-line bg-surface p-6 shadow-card">
        <div className="mb-4 flex gap-2">
          {(["login", "register"] as const).map((m) => <Btn key={m} variant={mode === m ? "primary" : "ghost"} onClick={() => setMode(m)}>{m === "login" ? "Sign in" : "Create organisation"}</Btn>)}
        </div>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(() => mode === "login" ? api("/auth/login", { body: { email: f.email, password: f.password } }) : api("/auth/register", { body: f })); }}>
          {mode === "register" && <div><Label>Organisation name</Label><Input required minLength={2} value={f.org_name} onChange={(e) => setF({ ...f, org_name: e.target.value })} /></div>}
          <div><Label>Email</Label><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
          <div><Label>Password (min 8 characters)</Label><Input type="password" required minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></div>
          {err && <ErrorBox msg={err} />}
          <Btn disabled={busy} type="submit" className="w-full">{mode === "login" ? "Sign in" : "Create organisation"}</Btn>
        </form>
      </div>
    </div>
  );
}
