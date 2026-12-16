import { Activity, BellRing, Bot, ClipboardCheck, Database } from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { C, Chart, axis, base } from "../components/Chart";
import { Badge, Panel, PageHeader, SeverityBadge, Spinner, Stat, StateBadge, cx } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, ORDER_LABEL, ago, fmtDate, fmtNum, shortId } from "../lib/format";

export default function Overview() {
  const { data: o } = useLive<any>("/overview", ["recording", "alarm", "agent_run", "recommendation", "governance", "status"]);
  const { data: hist } = useLive<any[]>("/telemetry/history?limit=160", ["recording"]);
  const { data: recs } = useLive<any[]>("/recommendations", ["agent_run", "recommendation"]);

  if (!o) return <Spinner />;
  const latest = o.latest;
  const bearingAlarm = o.active_alarms.find((a: any) => a.alarm_type === "BEARING_CONDITION");
  const ratio = latest && latest.threshold > 0 ? latest.anomaly_score / latest.threshold : null;
  const condition = bearingAlarm && bearingAlarm.state !== "RESOLVED" ? "ALARM" : latest?.is_anomaly ? "WATCH" : latest ? "NORMAL" : "NO DATA";
  const condTone = condition === "ALARM" ? "crit" : condition === "WATCH" ? "warn" : condition === "NORMAL" ? "ok" : "muted";
  const count = (state: string, type = "BEARING_CONDITION") =>
    o.alarm_counts.filter((c: any) => c.state === state && c.alarm_type === type).reduce((s: number, c: any) => s + c.n, 0);
  const rt = o.runtime;
  const openRecs = (recs ?? []).filter((r) => ["PENDING", "REVISION_REQUESTED", "ACCEPTED"].includes(r.status)).slice(0, 5);

  return (
    <div>
      <PageHeader kicker="Plant overview" title="PUMP_01 · Feedwater pump"
        subtitle="Real-time bearing condition, active alarms, and AI maintenance recommendations." />

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <HealthHero condition={condition} tone={condTone} latest={latest} ratio={ratio} alarm={bearingAlarm} rt={rt} />
        <div className="grid gap-4 sm:grid-cols-3 xl:grid-cols-1">
          <Stat label="Active alarms" icon={BellRing} value={count("OPEN") + count("ACKNOWLEDGED")}
            tone={count("OPEN") ? "crit" : "ok"} hint={`${count("OPEN")} open · ${count("RESOLVED")} resolved`} />
          <Stat label="Pending AI recommendations" icon={ClipboardCheck} value={o.recommendations_pending}
            tone={o.recommendations_pending ? "warn" : undefined} hint={`${o.recommendations_needing_review} for engineer review`} />
          <Stat label="Recordings processed" icon={Database} value={o.recordings.n}
            hint={`${o.recordings.valid ?? 0} valid`} />
        </div>
      </div>

      <div className="mt-4">
        <Panel title="Health score trend" icon={Activity}
          subtitle="Dashed line marks the anomaly alarm threshold."
          actions={<Link to="/live" className="text-xs text-brand hover:underline">Open Live →</Link>}>
          <ScoreTrend rows={hist ?? []} />
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Panel title="Active alarms" icon={BellRing} actions={<Link to="/alarms" className="text-xs text-brand hover:underline">All alarms →</Link>} pad={false}>
          <div className="divide-y divide-ink-700/60">
            {o.active_alarms.length === 0 && <div className="p-6 text-center text-sm text-fg-faint">No active alarms</div>}
            {o.active_alarms.map((a: any) => (
              <Link key={a.id} to={`/alarms/${a.id}`} className="flex items-center gap-3 px-4 py-3 transition hover:bg-ink-800/70">
                <div className={cx("h-9 w-1 rounded-full", a.state === "OPEN" ? "bg-crit" : a.state === "ACKNOWLEDGED" ? "bg-warn" : "bg-ok")} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 text-sm font-medium text-fg">
                    {a.alarm_type === "BEARING_CONDITION" ? "Bearing condition" : "Sensor data quality"}
                    <span className="font-mono text-xs text-fg-faint">#{shortId(a.id)}</span>
                  </div>
                  <div className="text-xs text-fg-muted">since {fmtDate(a.first_measurement_ts)} · {a.n_detections}/{a.n_observations} detections</div>
                </div>
                <SeverityBadge s={a.severity} />
                <StateBadge s={a.state} />
              </Link>
            ))}
          </div>
        </Panel>

        <Panel title="AI recommendations" icon={Bot} actions={<Link to="/agent" className="text-xs text-brand hover:underline">AI Agent →</Link>} pad={false}>
          <div className="divide-y divide-ink-700/60">
            {openRecs.map((r) => (
              <Link key={r.id} to={`/recommendations/${r.id}`} className="block px-4 py-3 transition hover:bg-ink-800/70">
                <div className="flex items-center gap-2">
                  <SeverityBadge s={r.priority} /><StateBadge s={r.status} />
                  {r.requires_engineer_review && <Badge tone="high">Review</Badge>}
                  <span className="ml-auto font-mono text-[11px] text-fg-faint">v{r.version} · {ago(r.created_at)}</span>
                </div>
                <p className="mt-1.5 line-clamp-2 text-xs text-fg-muted">{r.summary}</p>
              </Link>
            ))}
            {openRecs.length === 0 && <div className="p-6 text-center text-sm text-fg-faint">No open recommendations</div>}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function HealthHero({ condition, tone, latest, ratio, alarm, rt }: any) {
  const pct = ratio === null ? 0 : Math.min(ratio / 3, 1);
  const color = tone === "crit" ? C.crit : tone === "warn" ? C.warn : tone === "ok" ? C.ok : C.muted;
  return (
    <section className="relative overflow-hidden rounded-xl border border-ink-700/80 bg-gradient-to-br from-ink-800 to-ink-850 p-5 shadow-panel animate-fadein">
      <div className="absolute -right-20 -top-20 h-64 w-64 rounded-full opacity-20 blur-3xl" style={{ background: color }} />
      <div className="relative flex flex-col gap-6 md:flex-row md:items-center">
        <div className="relative mx-auto h-40 w-40 shrink-0">
          <svg viewBox="0 0 120 120" className="h-full w-full -rotate-[225deg]">
            <circle cx="60" cy="60" r="50" fill="none" stroke="#1e2934" strokeWidth="9" strokeDasharray="235.6 314.2" strokeLinecap="round" />
            <circle cx="60" cy="60" r="50" fill="none" stroke={color} strokeWidth="9" strokeLinecap="round"
              strokeDasharray={`${235.6 * pct} 314.2`} style={{ transition: "stroke-dasharray .8s ease" }} />
            <circle cx="60" cy="60" r="50" fill="none" stroke="#f8fafc" strokeWidth="2" strokeDasharray="1.2 313" strokeDashoffset={-78.5} opacity={0.55} />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <div className="font-mono text-3xl font-semibold tabular-nums text-fg">{ratio === null ? "—" : `${fmtNum(ratio, 2)}×`}</div>
            <div className="text-[10px] uppercase tracking-[0.16em] text-fg-faint">of threshold</div>
          </div>
        </div>
        <div className="flex-1">
          <div className="text-[11px] uppercase tracking-[0.18em] text-fg-faint">Machine condition</div>
          <div className="mt-1 flex items-center gap-3">
            <span className="text-3xl font-semibold tracking-tight" style={{ color }}>{condition}</span>
            {alarm && <SeverityBadge s={alarm.severity} />}
          </div>
          <p className="mt-1 text-sm text-fg-muted">
            {alarm ? <>Bearing alarm <Link className="text-brand hover:underline" to={`/alarms/${alarm.id}`}>#{shortId(alarm.id)}</Link> is {alarm.state.toLowerCase()}.</>
              : latest ? "No active bearing alarm." : "Start the replay on Live Monitoring to stream recordings."}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
            <Mini label="Operating" value={latest ? (latest.rpm > 0 ? "Running" : "Stopped") : "—"} />
            <Mini label="Speed" value={latest ? `${fmtNum(latest.rpm, 0)} rpm` : "—"} />
            <Mini label="Fault order" value={latest?.is_anomaly && latest?.details?.attribution ? `${latest.details.attribution}` : "none"}
              hint={latest?.is_anomaly && latest?.details?.attribution ? ORDER_LABEL[latest.details.attribution] : "no anomaly in latest recording"} />
            <Mini label="Last measured" value={fmtDate(latest?.original_timestamp)} hint={latest ? `processed ${ago(latest.processed_at)}` : undefined} />
          </div>
          <div className="mt-3 text-[11px] text-fg-faint">Replay {rt.replay.finished ? "finished" : rt.replay.running ? "running" : "paused"} · {rt.replay.position}/{rt.replay.total} · {rt.replay.mode}</div>
        </div>
      </div>
    </section>
  );
}

function Mini({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-[0.14em] text-fg-faint">{label}</div>
      <div className="font-mono text-sm text-fg">{value}</div>
      {hint && <div className="text-[11px] text-fg-faint">{hint}</div>}
    </div>
  );
}

function ScoreTrend({ rows }: { rows: any[] }) {
  const option = useMemo(() => {
    const valid = rows.filter((r) => r.primary);
    const thr = valid.length ? valid[valid.length - 1].primary.threshold : null;
    return base({
      grid: { left: 44, right: 16, top: 30, bottom: 30 },
      xAxis: { type: "category", data: valid.map((r) => fmtDate(r.original_timestamp)), ...axis({ boundaryGap: false, splitLine: { show: false } }) },
      yAxis: { type: "value", name: "score", ...axis() },
      series: [{
        name: valid[0]?.primary?.model ? MODEL_LABEL[valid[0].primary.model] : "Primary", type: "line", smooth: 0.25, symbol: "circle", symbolSize: 4, showSymbol: false,
        data: valid.map((r) => ({ value: r.primary.score, itemStyle: { color: r.primary.is_anomaly ? C.crit : C.brand } })),
        lineStyle: { width: 2, color: C.brand }, itemStyle: { color: C.brand },
        areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(45,212,191,0.25)" }, { offset: 1, color: "rgba(45,212,191,0)" }] } },
        markLine: thr !== null ? { silent: true, symbol: "none", lineStyle: { color: C.crit, type: "dashed" }, label: { color: C.crit, formatter: `threshold ${fmtNum(thr, 2)}`, position: "insideEndTop" }, data: [{ yAxis: thr }] } : undefined,
      }],
    });
  }, [rows]);
  if (!rows.length) return <div className="py-16 text-center text-sm text-fg-faint">No recordings processed yet</div>;
  return <Chart option={option} height={250} />;
}

