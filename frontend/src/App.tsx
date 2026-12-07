import React, { createContext, useContext, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api, auth } from "./api";
import { Btn, Spinner, cx } from "./ui";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Explorer from "./pages/Explorer";
import AddInfo from "./pages/AddInfo";
import Conflicts from "./pages/Conflicts";
import GraphPage from "./pages/GraphPage";
import TimeMachine from "./pages/TimeMachine";
import Assistant from "./pages/Assistant";
import Impact from "./pages/Impact";
import Audit from "./pages/Audit";
import SettingsPage from "./pages/Settings";
import DemoPage from "./pages/Demo";
import Evaluation from "./pages/Evaluation";

export type Me = { id: number; email: string; role: "admin" | "analyst" | "viewer"; org_name: string; is_demo: boolean };
const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx)!;

const NAV = [
  ["/", "Dashboard"], ["/memories", "Memory Explorer"], ["/add", "Add information"], ["/conflicts", "Conflict Centre"], ["/graph", "Knowledge Graph"],
  ["/time-machine", "Time Machine"], ["/assistant", "Memory Assistant"], ["/impact", "Impact Analysis"], ["/audit", "Sources & Audit"], ["/demo", "Demo"], ["/evaluation", "Evaluation"], ["/settings", "Settings"],
];

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(!!auth.token);
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useState(document.documentElement.getAttribute("data-theme") ?? "dark");
  useEffect(() => { if (auth.token) api("/auth/me").then(setMe).catch(() => auth.set(null)).finally(() => setLoading(false)); }, []);
  const toggle = () => { const t = theme === "dark" ? "light" : "dark"; setTheme(t); document.documentElement.setAttribute("data-theme", t); localStorage.setItem("mm_theme", t); };
  if (loading) return <div className="p-8"><Spinner /></div>;
  if (!me) return <Login onAuth={(token, u) => { auth.set(token); setMe(u); }} />;
  return (
    <MeCtx.Provider value={me}>
      <div className="flex min-h-full flex-col md:flex-row">
        <header className="flex items-center justify-between border-b border-line bg-surface px-4 py-3 md:hidden">
          <span className="font-display font-semibold">MemoryMesh X</span>
          <Btn variant="ghost" onClick={() => setOpen(!open)} aria-expanded={open}>Menu</Btn>
        </header>
        <nav aria-label="Main" className={cx("w-full shrink-0 border-r border-line bg-surface md:block md:w-60", open ? "block" : "hidden")}>
          <div className="hidden px-5 pb-2 pt-5 md:block">
            <div className="font-display text-lg font-semibold">MemoryMesh <span className="text-violet">X</span></div>
            <div className="mt-1 text-xs text-mute">Remembers, questions, verifies, evolves.</div>
          </div>
          <ul className="space-y-0.5 p-3">
            {NAV.map(([to, label]) => (
              <li key={to}>
                <NavLink to={to} end={to === "/"} onClick={() => setOpen(false)}
                  className={({ isActive }) => cx("block rounded-lg px-3 py-2 text-sm", isActive ? "bg-violet/15 font-medium text-violet" : "text-mute hover:bg-surface2 hover:text-ink")}>{label}</NavLink>
              </li>
            ))}
          </ul>
          <div className="space-y-2 border-t border-line p-4 text-xs text-mute">
            <div className="truncate" title={me.email}>{me.org_name}{me.is_demo && " (sandbox)"}</div>
            <div>{me.email.length > 26 ? me.email.slice(0, 24) + "…" : me.email} · {me.role}</div>
            <div className="flex gap-2"><Btn variant="ghost" onClick={toggle}>{theme === "dark" ? "Light" : "Dark"} theme</Btn><Btn variant="ghost" onClick={() => { auth.set(null); location.href = "/"; }}>Sign out</Btn></div>
          </div>
        </nav>
        <main className="min-w-0 flex-1 p-4 md:p-8">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/memories" element={<Explorer />} />
            <Route path="/add" element={<AddInfo />} />
            <Route path="/conflicts" element={<Conflicts />} />
            <Route path="/graph" element={<GraphPage />} />
            <Route path="/time-machine" element={<TimeMachine />} />
            <Route path="/assistant" element={<Assistant />} />
            <Route path="/impact" element={<Impact />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/demo" element={<DemoPage />} />
            <Route path="/evaluation" element={<Evaluation />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </main>
      </div>
    </MeCtx.Provider>
  );
}
