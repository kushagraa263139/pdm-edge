import { AlertTriangle, ArrowLeft, BookOpen, ClipboardCheck, FlaskConical, GitBranch, History, Lightbulb, ListChecks } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ActionFeedback, SignedBy, useAction } from "../components/ActionForm";
import { Badge, Button, KV, PageHeader, Panel, SeverityBadge, Spinner, StateBadge, Textarea } from "../components/ui";
import { useLive } from "../lib/events";
import { fmtTs, shortId } from "../lib/format";

export default function Recommendation() {
  const { id } = useParams();
  const { data, reload } = useLive<any>(`/recommendations/${id}`, ["recommendation", "agent_run"]);
  const act = useAction();
  const [comments, setComments] = useState("");
  if (!data) return <Spinner />;
  const r = data.recommendation;
  const decidable = r.status === "PENDING";

  const decide = (decision: string, msg: string) => act.run(`/recommendations/${r.id}/decision`, { decision, comments: comments || null }, msg, reload);

  return (
    <div>
      <Link to="/agent" className="mb-3 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"><ArrowLeft size={13} /> Agent</Link>
      <PageHeader kicker="Maintenance recommendation" title={`Recommendation #${shortId(r.id)} · v${r.version}`}
        actions={<><SeverityBadge s={r.priority} /><StateBadge s={r.status} />
          <Badge tone={r.confidence === "HIGH" ? "ok" : r.confidence === "LOW" ? "crit" : "warn"}>Confidence {r.confidence}</Badge></>} />

      {r.requires_engineer_review && (
        <div className="mb-4 flex items-start gap-3 rounded-xl border border-high/40 bg-high/10 p-4 text-sm animate-fadein">
          <AlertTriangle size={18} className="mt-0.5 shrink-0 text-high" />
          <div><div className="font-medium text-high">Escalated for engineer review</div><div className="mt-0.5 text-fg-muted">{r.escalation_reason}</div></div>
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <div className="grid content-start gap-4">
          <Panel title="Summary">
            <p className="text-[15px] leading-relaxed text-fg">{r.summary}</p>
            <div className="mt-4">
              <KV cols={4} items={[["Alarm", r.alarm_id ? <Link className="text-brand hover:underline" to={`/alarms/${r.alarm_id}`}>#{shortId(r.alarm_id)}</Link> : "—"],
                ["Alarm severity", r.alarm_severity ?? "—"], ["Source", r.source],
                ["Agent run", r.agent_run_id ? <Link className="text-brand hover:underline" to={`/agent/runs/${r.agent_run_id}`}>{shortId(r.agent_run_id)}</Link> : "—"]]} />
            </div>
          </Panel>
          <Panel title="Evidence (measured facts)" icon={FlaskConical} subtitle="Each statement names the tool whose output supports it">
            <ul className="space-y-2.5">
              {r.evidence.map((e: any, i: number) => (
                <li key={i} className="flex gap-3 text-sm">
                  <Badge tone="brand" className="mt-0.5 shrink-0 normal-case tracking-normal">{e.source_tool}</Badge>
                  <span className="text-fg-muted">{e.statement}</span>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Hypotheses" icon={Lightbulb} subtitle="Possible explanations, explicitly not confirmed">
            <ul className="space-y-2 text-sm text-fg-muted">{r.hypotheses.map((h: string, i: number) => <li key={i}>{h}</li>)}</ul>
          </Panel>
          <Panel title="Suggested inspection steps" icon={ListChecks} subtitle="Bracketed references are the retrieved knowledge-base sections">
            <ol className="space-y-2.5">
              {r.inspection_steps.map((s: string, i: number) => {
                const m = s.match(/^(.*?)\s*\[KB: (.*?)\]$/);
                return (
                  <li key={i} className="flex gap-3 text-sm">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-ink-700 font-mono text-[11px] text-fg-muted">{i + 1}</span>
                    <span className="text-fg">{m ? m[1] : s}
                      {m && <span className="ml-2 inline-flex items-center gap-1 text-[11px] text-info"><BookOpen size={11} />{m[2]}</span>}</span>
                  </li>
                );
              })}
            </ol>
          </Panel>
          <Panel title="Uncertainty & limitations"><p className="text-sm text-fg-muted">{r.uncertainty_and_limitations}</p></Panel>
        </div>

        <div className="grid content-start gap-4">
          <Panel title="Engineer decision" icon={ClipboardCheck}
            subtitle="Accepting authorises the recommended maintenance work. The system never acts on equipment itself.">
            {decidable ? (
              <div className="space-y-3">
                <Textarea placeholder="Comments. Required for a revision request: say what evidence or analysis should change." value={comments} onChange={(e) => setComments(e.target.value)} rows={4} />
                <SignedBy />
                <div className="flex flex-wrap gap-2">
                  <Button variant="primary" busy={act.busy} onClick={() => decide("ACCEPT", "Accepted: maintenance work authorised.")}>Accept</Button>
                  <Button busy={act.busy} disabled={!comments.trim()} onClick={() => decide("REQUEST_REVISION", "Revision requested: the agent will re-investigate.")}>Request revision</Button>
                  <Button variant="danger" busy={act.busy} onClick={() => decide("REJECT", "Rejected.")}>Reject</Button>
                </div>
              </div>
            ) : (
              <div className="text-sm text-fg-muted">Status <StateBadge s={r.status} />. {r.status === "SUPERSEDED" ? "A newer version replaced this one." : "No decision pending."}</div>
            )}
            <ActionFeedback error={act.error} done={act.done} />
            {r.reviewer_feedback && <div className="mt-3 rounded-lg border border-violet/30 bg-violet/5 p-3 text-xs text-fg-muted">Engineer feedback addressed: “{r.reviewer_feedback}”</div>}
          </Panel>
          <Panel title="Version chain" icon={GitBranch}>
            <KV cols={2} items={[["Version", `v${r.version}`], ["Supersedes", r.parent_id ? <Link className="text-brand hover:underline" to={`/recommendations/${r.parent_id}`}>#{shortId(r.parent_id)}</Link> : "—"]]} />
          </Panel>
          <Panel title="Workflow history" icon={History} subtitle="Append-only">
            <ol className="space-y-3">
              {data.events.map((e: any) => (
                <li key={e.id} className="text-xs">
                  <div className="flex items-center gap-2"><span className="font-medium text-fg">{e.event_type}</span><span className="font-mono text-fg-faint">{fmtTs(e.created_at)}</span></div>
                  <div className="text-fg-muted">{e.actor}{e.details?.decision ? ` · ${e.details.decision}` : ""}{e.details?.comments ? ` · “${e.details.comments}”` : ""}
                    {e.details?.note ? ` · ${e.details.note}` : ""}{e.details?.superseded_by ? ` · by #${shortId(e.details.superseded_by)}` : ""}</div>
                </li>
              ))}
            </ol>
          </Panel>
        </div>
      </div>
    </div>
  );
}
