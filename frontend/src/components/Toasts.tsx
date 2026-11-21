import { AlertTriangle, Bot, CheckCircle2, Info, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useEvents, type LiveEvent } from "../lib/events";
import { cx } from "./ui";

type Toast = { id: number; tone: "crit" | "ok" | "info" | "warn"; title: string; body?: string };
let seq = 0;

function toToast(e: LiveEvent): Toast | null {
  const d = e.data ?? {};
  if (e.type === "alarm") {
    const t = d.transition;
    if (!t) return null;
    const tone = t === "OPENED" || t === "ESCALATED" || t === "REOPENED" ? "crit" : t === "RESOLVED" || t === "CLOSED" ? "ok" : "info";
    const kind = d.alarm_type === "SENSOR_DATA_QUALITY" ? "Sensor data-quality alarm" : "Bearing alarm";
    return { id: ++seq, tone, title: `${kind} ${t.toLowerCase()}`, body: d.severity ? `Severity ${d.severity}` : d.actor ? `by ${d.actor}` : undefined };
  }
  if (e.type === "agent_run" && d.status) {
    return { id: ++seq, tone: d.status === "FAILED" ? "crit" : d.status === "ESCALATED" ? "warn" : "info",
      title: `Agent investigation ${d.status.toLowerCase()}`, body: d.conclusion?.slice(0, 140) ?? d.error };
  }
  if (e.type === "error") return { id: ++seq, tone: "crit", title: `${d.component ?? "System"} error`, body: d.message?.slice(0, 160) };
  return null;
}

export function Toasts() {
  const { subscribe } = useEvents();
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => subscribe((e) => {
    const t = toToast(e);
    if (!t) return;
    setItems((xs) => [t, ...xs].slice(0, 4));
    window.setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== t.id)), 7000);
  }), [subscribe]);

  const icon = { crit: AlertTriangle, ok: CheckCircle2, info: Bot, warn: Info };
  const ring = { crit: "ring-crit/40", ok: "ring-ok/40", info: "ring-info/40", warn: "ring-warn/40" };
  const color = { crit: "text-crit", ok: "text-ok", info: "text-info", warn: "text-warn" };
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[340px] flex-col gap-2">
      {items.map((t) => {
        const I = icon[t.tone];
        return (
          <div key={t.id} className={cx("pointer-events-auto flex gap-3 rounded-xl bg-ink-850/95 p-3 shadow-2xl ring-1 backdrop-blur animate-slidein", ring[t.tone])}>
            <I size={17} className={cx("mt-0.5 shrink-0", color[t.tone])} />
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium text-fg">{t.title}</div>
              {t.body && <div className="mt-0.5 text-xs text-fg-muted">{t.body}</div>}
            </div>
            <button onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))} className="text-fg-faint hover:text-fg"><X size={14} /></button>
          </div>
        );
      })}
    </div>
  );
}
