import { ArrowLeft, Bot, CheckCheck, History, Lock, Waves } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ActionFeedback, SignedBy, useAction } from "../components/ActionForm";
import { C, Chart, axis, base } from "../components/Chart";
import { Badge, Button, KV, PageHeader, Panel, SeverityBadge, Spinner, StateBadge, Stepper, Table, Td, Textarea, cx } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, ago, fmtDate, fmtNum, fmtTs, shortId } from "../lib/format";

const STEPS = ["OPEN", "ACKNOWLEDGED", "RESOLVED", "CLOSED"];
const EV_TONE: Record<string, string> = { OPENED: "bg-crit", ESCALATED: "bg-high", REOPENED: "bg-crit", ACKNOWLEDGED: "bg-warn", RESOLVED: "bg-ok", CLOSED: "bg-fg-faint" };

export default function AlarmDetail() {
  const { id } = useParams();
  const { data, reload } = useLive<any>(`/alarms/${id}`, ["alarm", "recording", "agent_run", "recommendation"]);
  const ack = useAction();
  const close = useAction();
  const [ackComment, setAckComment] = useState("");
  const [closeComment, setCloseComment] = useState("");
  if (!data) return <Spinner />;
  const a = data.alarm;
  const stepIdx = a.state === "CLOSED" ? 3 : a.state === "RESOLVED" ? 2 : a.state === "ACKNOWLEDGED" ? 1 : 0;
  const isBearing = a.alarm_type === "BEARING_CONDITION";

  return (
    <div>
      <Link to="/alarms" className="mb-3 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"><ArrowLeft size={13} /> Alarms</Link>
      <PageHeader kicker={isBearing ? "Bearing condition alarm" : "Sensor data-quality alarm"} title={`Alarm #${shortId(a.id)}`}
        subtitle={isBearing ? `Driven by ${MODEL_LABEL[a.model_name] ?? a.model_name} v${a.model_version}` : "Opened by consecutive invalid recordings (validation or contract failures)"}
        actions={<><SeverityBadge s={a.severity} /><StateBadge s={a.state} /></>} />

      <Panel>
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <Stepper steps={STEPS} current={stepIdx} />
          <KV cols={4} items={[["Opened", fmtTs(a.opened_at)], ["First measured", fmtDate(a.first_measurement_ts)],
            ["Detections", `${a.n_detections}/${a.n_observations}`], ["Consecutive normals", a.consecutive_normals ?? 0]]} />
        </div>
        {a.reopen_count > 0 && <div className="mt-3 text-xs text-warn">Reopened {a.reopen_count} time(s) after resolution.</div>}
      </Panel>

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.6fr_1fr]">
        <Panel title="Observations" icon={Waves} subtitle="Every recording observed by this alarm (append-only history)">
          {isBearing ? <ObsChart obs={data.observations} /> : <SensorObs obs={data.observations} />}
        </Panel>
        <div className="grid content-start gap-4">
          <Panel title="Acknowledge" icon={CheckCheck}>
            {a.acknowledged_at ? (
              <div className="text-sm text-fg-muted">Acknowledged by <span className="text-fg">{a.acknowledged_by}</span> {ago(a.acknowledged_at)}.</div>
            ) : a.state === "CLOSED" ? <div className="text-sm text-fg-faint">Alarm is closed.</div> : (
              <div className="space-y-2">
                <Textarea placeholder="Optional comment (e.g. vibration technician informed)" value={ackComment} onChange={(e) => setAckComment(e.target.value)} />
                <div className="flex items-center justify-between gap-2">
                  <SignedBy />
                  <Button variant="primary" busy={ack.busy} onClick={() => ack.run(`/alarms/${a.id}/acknowledge`, { comment: ackComment || null }, "Acknowledged.", reload)}>Acknowledge</Button>
                </div>
              </div>
            )}
            <ActionFeedback error={ack.error} done={ack.done} />
          </Panel>
          <Panel title="Close alarm" icon={Lock} subtitle="Only possible once the condition is RESOLVED and the alarm is acknowledged. Justification is mandatory.">
            {a.state === "CLOSED" ? (
              <div className="text-sm text-fg-muted">Closed by <span className="text-fg">{a.closed_by}</span> on {fmtTs(a.closed_at)}.</div>
            ) : (
              <div className="space-y-2">
                <Textarea placeholder="Justification (≥ 10 characters), e.g. bearing replaced under WO-1234, verified by vibration survey" value={closeComment}
                  onChange={(e) => setCloseComment(e.target.value)} disabled={a.state !== "RESOLVED"} />
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-fg-faint">{a.state !== "RESOLVED" ? `Condition still active (${a.state}).` : !a.acknowledged_at ? "Acknowledge first." : "Ready to close."}</span>
                  <Button variant="danger" busy={close.busy} disabled={a.state !== "RESOLVED" || closeComment.trim().length < 10}
                    onClick={() => close.run(`/alarms/${a.id}/close`, { comment: closeComment }, "Alarm closed.", reload)}>Close alarm</Button>
                </div>
              </div>
            )}
            <ActionFeedback error={close.error} done={close.done} />
          </Panel>
        </div>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Panel title="Lifecycle events" icon={History} subtitle="Append-only audit log">
          <ol className="relative space-y-4 border-l border-ink-700 pl-5">
            {data.events.map((e: any) => (
              <li key={e.id} className="relative">
                <span className={cx("absolute -left-[26px] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-ink-850", EV_TONE[e.event_type] ?? "bg-info")} />
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-fg">{e.event_type}</span>
                  {e.severity && <SeverityBadge s={e.severity} />}
                  <span className="font-mono text-[11px] text-fg-faint">{fmtTs(e.created_at)}</span>
                </div>
                <div className="mt-0.5 text-xs text-fg-muted">
                  {e.actor === "SYSTEM" ? "Alarm manager" : e.actor}{e.recording_id ? ` · at ${e.recording_id}` : ""}{e.comment ? ` · ${e.comment}` : ""}
                </div>
              </li>
            ))}
          </ol>
        </Panel>
        <Panel title="Agent investigations & recommendations" icon={Bot} pad={false}>
          <Table dense head={["Run", "Trigger", "Status", "Confidence", "Started"]} empty="No agent runs for this alarm">
            {data.agent_runs.map((r: any) => (
              <tr key={r.id}>
                <Td mono><Link className="text-brand hover:underline" to={`/agent/runs/${r.id}`}>{shortId(r.id)}</Link></Td>
                <Td>{r.trigger}</Td><Td><StateBadge s={r.status} /></Td><Td>{r.confidence ? <StateBadge s={r.confidence} /> : "—"}</Td>
                <Td className="text-fg-muted">{ago(r.started_at)}</Td>
              </tr>
            ))}
          </Table>
          <div className="border-t border-ink-700/70" />
          <Table dense head={["Recommendation", "Version", "Priority", "Status", "Review"]} empty="No recommendations">
            {data.recommendations.map((r: any) => (
              <tr key={r.id}>
                <Td mono><Link className="text-brand hover:underline" to={`/recommendations/${r.id}`}>{shortId(r.id)}</Link></Td>
                <Td mono>v{r.version}</Td><Td><SeverityBadge s={r.priority} /></Td><Td><StateBadge s={r.status} /></Td>
                <Td>{r.requires_engineer_review ? <Badge tone="high">Escalated</Badge> : "—"}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
      </div>
    </div>
  );
}

function ObsChart({ obs }: { obs: any[] }) {
  const option = useMemo(() => {
    const o = obs.filter((x) => x.score !== null);
    return base({
      legend: { show: false },
      xAxis: { type: "category", data: o.map((x) => fmtDate(x.measurement_ts)), ...axis({ splitLine: { show: false } }) },
      yAxis: { type: "value", name: "primary score", ...axis() },
      series: [{
        type: "bar", barMaxWidth: 14, name: "score",
        data: o.map((x) => ({ value: x.score, itemStyle: { color: x.is_anomaly ? ({ HIGH: C.high, MEDIUM: C.warn, LOW: C.info } as any)[x.severity] ?? C.crit : C.ok, borderRadius: [3, 3, 0, 0] } })),
      }],
    });
  }, [obs]);
  return (
    <>
      <Chart option={option} height={260} />
      <div className="mt-2 flex gap-4 text-[11px] text-fg-muted">
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-ok" />normal</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-info" />LOW</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-warn" />MEDIUM</span>
        <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-high" />HIGH</span>
        <span className="ml-auto">{fmtNum(obs.length, 0)} observations</span>
      </div>
    </>
  );
}

function SensorObs({ obs }: { obs: any[] }) {
  return (
    <Table dense head={["Recording", "Measured", "Outcome"]}>
      {obs.map((o) => (
        <tr key={o.id}><Td mono>{o.recording_id}</Td><Td mono>{fmtDate(o.measurement_ts)}</Td>
          <Td>{o.is_anomaly ? <Badge tone="crit">Invalid</Badge> : <Badge tone="ok">Valid</Badge>}</Td></tr>
      ))}
    </Table>
  );
}
