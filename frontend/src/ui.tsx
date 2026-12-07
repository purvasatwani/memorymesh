import React, { useEffect, useState } from "react";

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(" ");

export function Card({ title, right, children, className }: { title?: React.ReactNode; right?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-xl border border-line bg-surface shadow-card", className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h2 className="font-display text-[15px] font-semibold">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

const TONES: Record<string, string> = {
  violet: "bg-violet/15 text-violet border-violet/30", sky: "bg-sky/15 text-sky border-sky/30", ok: "bg-ok/15 text-ok border-ok/30",
  warn: "bg-warn/15 text-warn border-warn/30", bad: "bg-bad/15 text-bad border-bad/30", mute: "bg-surface2 text-mute border-line",
};
export function Badge({ tone = "mute", children, title }: { tone?: keyof typeof TONES | string; children: React.ReactNode; title?: string }) {
  return <span title={title} className={cx("inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap", TONES[tone] ?? TONES.mute)}>{children}</span>;
}
export const OUTCOME_TONE: Record<string, string> = { CREATE: "sky", REPLACE: "violet", MODIFY: "ok", COEXIST: "ok", REJECT: "bad", PENDING_VERIFICATION: "warn", NO_FACT: "mute" };
export const OutcomeBadge = ({ o }: { o: string }) => <Badge tone={OUTCOME_TONE[o] ?? "mute"}>{o.replace("_", " ")}</Badge>;
const STATUS_TONE: Record<string, string> = { active: "ok", historical: "mute", pending: "warn", rejected: "bad", corrected: "mute", archived: "mute", open: "warn", resolved: "ok", auto_resolved: "mute" };
export const StatusBadge = ({ s }: { s: string }) => <Badge tone={STATUS_TONE[s] ?? "mute"}>{s.replace("_", " ")}</Badge>;

export function Btn({ variant = "primary", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" | "ok" }) {
  const v = { primary: "bg-violet text-white hover:brightness-110", ghost: "border border-line bg-surface2 hover:border-violet", danger: "bg-bad/90 text-white hover:brightness-110", ok: "bg-ok text-[#06231a] hover:brightness-110" }[variant];
  return <button {...p} className={cx("rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:opacity-50 disabled:cursor-not-allowed", v, className)} />;
}
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx("w-full rounded-lg border border-line bg-bg px-3 py-1.5 text-sm placeholder:text-mute", p.className)} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx("rounded-lg border border-line bg-bg px-3 py-1.5 text-sm", p.className)} />;
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx("w-full rounded-lg border border-line bg-bg px-3 py-2 text-sm placeholder:text-mute", p.className)} />;
export const Label = ({ children }: { children: React.ReactNode }) => <label className="mb-1 block text-xs text-mute">{children}</label>;

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div role="status" className="flex items-center gap-2 py-6 text-mute"><span className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-violet" />{label}…</div>;
}
export const ErrorBox = ({ msg }: { msg: string }) => <div role="alert" className="rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">{msg}</div>;
export const Empty = ({ children }: { children: React.ReactNode }) => <div className="rounded-lg border border-dashed border-line px-4 py-8 text-center text-mute">{children}</div>;

export function ConfBar({ v, className }: { v: number; className?: string }) {
  const tone = v >= 75 ? "bg-ok" : v >= 55 ? "bg-sky" : v >= 40 ? "bg-warn" : "bg-bad";
  return (
    <div className={cx("flex items-center gap-2", className)} title="Heuristic trust score, not a calibrated probability">
      <div className="h-1.5 w-16 overflow-hidden rounded bg-surface2"><div className={cx("h-full", tone)} style={{ width: `${Math.max(2, v)}%` }} /></div>
      <span className="num text-xs">{Math.round(v)}</span>
    </div>
  );
}

export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  useEffect(() => { const h = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h); }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={onClose}>
      <aside role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()} className="h-full w-full max-w-xl overflow-y-auto border-l border-line bg-surface p-5 shadow-card scroll-thin">
        <div className="mb-4 flex items-center justify-between"><h2 className="font-display text-lg font-semibold">{title}</h2><Btn variant="ghost" onClick={onClose}>Close</Btn></div>
        {children}
      </aside>
    </div>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: any[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true; setLoading(true);
    fn().then((d) => alive && (setData(d), setError(null))).catch((e) => alive && setError(e.message)).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}

export function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto scroll-thin">
      <table className="w-full text-left text-sm">
        <thead><tr className="border-b border-line text-xs text-mute">{head.map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export const Td = ({ children, className }: { children?: React.ReactNode; className?: string }) => <td className={cx("px-3 py-2 align-top", className)}>{children}</td>;

export function Stat({ label, value, tone, hint }: { label: string; value: React.ReactNode; tone?: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-3 shadow-card" title={hint}>
      <div className="text-xs text-mute">{label}</div>
      <div className={cx("num mt-1 font-display text-2xl font-semibold", tone)}>{value}</div>
    </div>
  );
}

export function Collapsible({ title, children, defaultOpen = false }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) {
  const [o, setO] = useState(defaultOpen);
  return (
    <div className="rounded-lg border border-line">
      <button className="flex w-full items-center justify-between px-3 py-2 text-left text-sm font-medium" onClick={() => setO(!o)} aria-expanded={o}>
        {title}<span className="text-mute">{o ? "−" : "+"}</span>
      </button>
      {o && <div className="border-t border-line px-3 py-3">{children}</div>}
    </div>
  );
}
