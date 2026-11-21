import { AlertTriangle, ArrowLeft, Brain, CheckCircle2, FilePen, Flag, PlayCircle, ShieldCheck, Wrench, XCircle, Zap } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Badge, JsonView, KV, PageHeader, Panel, Spinner, StateBadge, cx } from "../components/ui";
import { useLive } from "../lib/events";
import { fmtNum, fmtTs, shortId } from "../lib/format";

const ICON: Record<string, any> = { TRIGGER: PlayCircle, TOOL: Wrench, ANALYSIS: Brain, REVISE: FilePen, DRAFT: FilePen, VERIFY: ShieldCheck, ESCALATE: Flag, ACTION: Zap };
const TONE: Record<string, string> = {
  TRIGGER: "text-info bg-info/10 ring-info/30", TOOL: "text-brand bg-brand/10 ring-brand/30", ANALYSIS: "text-violet bg-violet/10 ring-violet/30",
  REVISE: "text-warn bg-warn/10 ring-warn/30", DRAFT: "text-fg bg-ink-700 ring-ink-500", VERIFY: "text-ok bg-ok/10 ring-ok/30",
  ESCALATE: "text-high bg-high/10 ring-high/30", ACTION: "text-brand bg-brand/10 ring-brand/30",
};

export default function AgentRun() {
  const { id } = useParams();
  const { data } = useLive<any>(`/agent/runs/${id}`, ["agent_run"]);
  if (!data) return <Spinner />;
  const r = data.run;
  const tools = data.steps.filter((s: any) => s.step_type === "TOOL");

  return (
    <div>
      <Link to="/agent" className="mb-3 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"><ArrowLeft size={13} /> Agent</Link>
      <PageHeader kicker="Investigation trace" title={`Run ${shortId(r.id)}`}
        subtitle="Auditable record of actions taken: tools invoked with their inputs and outputs, analysis summaries, verification and resulting actions. Not private reasoning."
        actions={<><StateBadge s={r.status} />{r.confidence && <Badge tone={r.confidence === "HIGH" ? "ok" : r.confidence === "LOW" ? "crit" : "warn"}>Confidence {r.confidence}</Badge>}</>} />

      <Panel>
        <KV cols={4} items={[["Trigger", r.trigger], ["Alarm", r.alarm_id ? <Link className="text-brand hover:underline" to={`/alarms/${r.alarm_id}`}>#{shortId(r.alarm_id)}</Link> : "—"],
          ["Engine", r.engine], ["Tools invoked", tools.length], ["Started", fmtTs(r.started_at)], ["Finished", fmtTs(r.finished_at)],
          ["Recommendation", r.recommendation_id ? <Link className="text-brand hover:underline" to={`/recommendations/${r.recommendation_id}`}>#{shortId(r.recommendation_id)}</Link> : "—"],
          ["Trigger recording", r.trigger_recording_id ?? "—"]]} />
        {r.conclusion && <div className="mt-4 rounded-lg border border-ink-700 bg-ink-900/60 p-3 text-sm text-fg">{r.conclusion}</div>}
        {r.error && <div className="mt-4 rounded-lg border border-crit/30 bg-crit/10 p-3 text-sm text-crit">{r.error}</div>}
      </Panel>

      <div className="mt-4">
        <Panel title="Activity trace" subtitle={`${data.steps.length} steps`}>
          <ol className="relative space-y-3">
            {data.steps.map((s: any) => {
              const I = ICON[s.step_type] ?? Zap;
              return (
                <li key={s.id} className="flex gap-3 animate-fadein">
                  <div className="flex flex-col items-center">
                    <span className={cx("flex h-8 w-8 items-center justify-center rounded-lg ring-1 ring-inset", TONE[s.step_type])}><I size={15} /></span>
                    <span className="mt-1 w-px flex-1 bg-ink-700" />
                  </div>
                  <div className="min-w-0 flex-1 rounded-lg border border-ink-700 bg-ink-900/50 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-fg-faint">{s.seq}. {s.step_type}</span>
                      {s.name && <span className="font-mono text-xs text-fg">{s.name}</span>}
                      {s.ok ? <CheckCircle2 size={13} className="text-ok" /> : <XCircle size={13} className="text-crit" />}
                      {s.duration_ms !== null && <span className="ml-auto font-mono text-[11px] text-fg-faint">{fmtNum(s.duration_ms, 1)} ms</span>}
                    </div>
                    <p className={cx("mt-1 text-sm", s.step_type === "ESCALATE" ? "text-high" : "text-fg-muted")}>
                      {s.step_type === "ESCALATE" && <AlertTriangle size={13} className="mr-1 inline" />}{s.summary}
                    </p>
                    {(s.input || s.output) && <div className="mt-2"><JsonView value={{ input: s.input, output: s.output }} /></div>}
                  </div>
                </li>
              );
            })}
          </ol>
        </Panel>
      </div>
    </div>
  );
}
