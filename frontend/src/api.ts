const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";
export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s; } }

export const auth = {
  get token() { return localStorage.getItem("mm_token"); },
  set(t: string | null) { t ? localStorage.setItem("mm_token", t) : localStorage.removeItem("mm_token"); },
};

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData; params?: Record<string, any> } = {}): Promise<T> {
  const q = opts.params ? "?" + new URLSearchParams(Object.entries(opts.params).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)])).toString() : "";
  const headers: Record<string, string> = {};
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  if (opts.body) headers["Content-Type"] = "application/json";
  const res = await fetch(`${BASE}/api${path}${q}`, { method: opts.method ?? (opts.body || opts.form ? "POST" : "GET"), headers, body: opts.form ?? (opts.body ? JSON.stringify(opts.body) : undefined) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && auth.token) { auth.set(null); location.reload(); }
    const d = data?.error?.details;
    throw new ApiError((data?.error?.message ?? res.statusText) + (d ? ": " + d.map((x: any) => `${x.field} ${x.message}`).join("; ") : ""), res.status);
  }
  return data as T;
}

export const fmtDate = (s?: string | null) => (s ? s.slice(0, 10) : "unknown");
export const fmtDT = (s?: string | null) => (s ? s.replace("T", " ").slice(0, 16) : "unknown");
