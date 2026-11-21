import { Activity, BellRing, Bot, Cpu, Gauge, LayoutDashboard, Menu, Server, ShieldCheck, UserRound, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useEvents } from "../lib/events";
import { useIdentity } from "../lib/identity";
import { MODEL_LABEL } from "../lib/format";
import { cx } from "./ui";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/live", label: "Live Monitoring", icon: Activity },
  { to: "/models", label: "ML Monitoring", icon: Cpu },
  { to: "/alarms", label: "Alarms", icon: BellRing },
  { to: "/agent", label: "Maintenance Agent", icon: Bot },
  { to: "/governance", label: "Governance", icon: ShieldCheck },
  { to: "/system", label: "System", icon: Server },
];

function Dot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-fg-muted">
      <span className={cx("h-2 w-2 rounded-full", ok ? "bg-ok animate-pulsering" : "bg-crit")} />
      {label}
    </span>
  );
}

export function Layout({ children }: { children: ReactNode }) {
  const { connected, status } = useEvents();
  const { actor, setActor } = useIdentity();
  const [open, setOpen] = useState(false);
  const opcua = status?.opcua?.client_connected ?? false;
  const running = status?.replay?.running ?? false;

  const nav = (
    <nav className="flex flex-col gap-0.5">
      {NAV.map((n) => (
        <NavLink key={n.to} to={n.to} end={n.end} onClick={() => setOpen(false)}
          className={({ isActive }) => cx("group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium transition-all",
            isActive ? "bg-ink-750 text-fg" : "text-fg-muted hover:bg-ink-800 hover:text-fg")}>
          {({ isActive }) => (
            <>
              {isActive && <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-brand" />}
              <n.icon size={16} className={cx(isActive ? "text-brand" : "text-fg-faint group-hover:text-fg-muted")} />
              {n.label}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top_left,rgba(45,212,191,0.06),transparent_45%),radial-gradient(ellipse_at_bottom_right,rgba(56,189,248,0.04),transparent_40%)]">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-ink-700/70 bg-ink-900/95 px-3 py-4 lg:flex">
        <Brand />
        <div className="mt-6 flex-1">{nav}</div>
        <AssetCard status={status} />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 bg-black/60 lg:hidden" onClick={() => setOpen(false)}>
          <aside className="h-full w-64 border-r border-ink-700 bg-ink-900 px-3 py-4 animate-slidein" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between"><Brand /><button onClick={() => setOpen(false)} className="text-fg-muted"><X size={18} /></button></div>
            <div className="mt-6">{nav}</div>
          </aside>
        </div>
      )}

      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-ink-700/70 bg-ink-900/85 px-4 py-2.5 backdrop-blur-md md:px-8">
          <button className="text-fg-muted lg:hidden" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu size={18} /></button>
          <span className="inline-flex items-center gap-2 rounded-md bg-violet/10 px-2 py-1 text-[11px] font-semibold uppercase tracking-wider text-violet ring-1 ring-inset ring-violet/25"
            title={status?.data_source?.label}>
            Historical replay · SCA Case 4
          </span>
          <Dot ok={connected} label={connected ? "Live stream" : "Backend unreachable"} />
          <Dot ok={opcua} label={opcua ? "OPC UA connected" : "OPC UA down"} />
          <span className="hidden text-xs text-fg-muted sm:inline">
            Replay <span className={running ? "text-ok" : "text-fg-faint"}>{running ? "running" : "paused"}</span>
          </span>
          <span className="hidden text-xs text-fg-muted md:inline">
            Primary <span className="text-fg">{MODEL_LABEL[status?.edge?.primary_model] ?? "—"}</span>
          </span>
          <div className="ml-auto flex items-center gap-2">
            <UserRound size={15} className={actor ? "text-brand" : "text-warn"} />
            <input value={actor} onChange={(e) => setActor(e.target.value)} placeholder="Your name (signs actions)"
              className="w-36 sm:w-44 rounded-md border border-ink-600 bg-ink-850 px-2 py-1 text-xs text-fg outline-none placeholder:text-fg-faint focus:border-brand/60" />
          </div>
        </header>
        {!connected && (
          <div className="border-b border-crit/30 bg-crit/10 px-8 py-2 text-xs text-crit">
            Lost connection to the backend. Data shown may be stale; reconnecting automatically…
          </div>
        )}
        <main className="mx-auto max-w-[1600px] px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-brand/25 to-info/10 ring-1 ring-brand/30">
        <Gauge size={17} className="text-brand" />
      </div>
      <div>
        <div className="text-sm font-semibold tracking-tight text-fg">PdM Edge</div>
        <div className="text-[10px] uppercase tracking-[0.18em] text-fg-faint">Condition monitoring</div>
      </div>
    </div>
  );
}

function AssetCard({ status }: { status: any }) {
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-850 p-3 text-xs">
      <div className="text-[10px] uppercase tracking-[0.16em] text-fg-faint">Asset</div>
      <div className="mt-1 font-medium text-fg">PUMP_01 · Feedwater pump</div>
      <div className="text-fg-muted">Bearing SKF 7328 BCBM</div>
      <div className="mt-2 flex items-center justify-between text-fg-faint">
        <span>Edge processed</span>
        <span className="font-mono text-fg-muted">{status?.edge?.processed ?? "—"}</span>
      </div>
    </div>
  );
}
