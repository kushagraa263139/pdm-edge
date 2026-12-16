import { Bot, KeyRound, ListChecks } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, PageHeader, Panel, SeverityBadge, Spinner, StateBadge, Table, Tabs, Td } from "../components/ui";
import { useLive } from "../lib/events";
import { ago, shortId } from "../lib/format";

export default function Agent() {
  const { data: st } = useLive<any>("/agent/status", ["agent_run"]);
  const { data: runs } = useLive<any[]>("/agent/runs", ["agent_run", "recommendation"]);
  const { data: recs } = useLive<any[]>("/recommendations", ["agent_run", "recommendation"]);
  const [tab, setTab] = useState<"open" | "all">("open");
  if (!st || !runs || !recs) return <Spinner />;
  const llm = st.llm;
  const shown = recs.filter((r) => tab === "all" || ["PENDING", "REVISION_REQUESTED", "ACCEPTED"].includes(r.status));

  return (
    <div>
      <PageHeader kicker="AI Assistant" title="AI Maintenance Agent"
        subtitle="Automatically investigates every alarm and drafts verified maintenance recommendations for engineer approval."
        actions={llm.active_route
          ? <Badge tone="ok" dot>LLM active · {llm.active_route} ({llm.model ?? "default"})</Badge>
          : <Badge tone="warn" dot>Offline fallback · LLM disabled</Badge>} />

      <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
        <Panel title="Recommendations" icon={ListChecks} pad={false}
          actions={<Tabs value={tab} onChange={setTab} items={[{ id: "open", label: "Open" }, { id: "all", label: `All (${recs.length})` }]} />}>
          <div className="divide-y divide-ink-700/60">
            {shown.length === 0 && <div className="p-8 text-center text-sm text-fg-faint">No recommendations in this view</div>}
            {shown.map((r) => (
              <Link key={r.id} to={`/recommendations/${r.id}`} className="block px-4 py-3.5 transition hover:bg-ink-800/60">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge s={r.priority} /><StateBadge s={r.status} />
                  <Badge tone={r.confidence === "HIGH" ? "ok" : r.confidence === "LOW" ? "crit" : "warn"}>Confidence {r.confidence ?? "—"}</Badge>
                  {r.requires_engineer_review && <Badge tone="high">Review</Badge>}
                  <span className="ml-auto font-mono text-[11px] text-fg-faint">v{r.version} · {ago(r.created_at)}</span>
                </div>
                <p className="mt-2 text-sm text-fg-muted">{r.summary}</p>
              </Link>
            ))}
          </div>
        </Panel>

        <Panel title="LLM Engine" icon={KeyRound}>
          <ul className="space-y-2 text-sm">
            <li className="flex justify-between"><span className="text-fg-muted">Engine</span><span className="text-fg">{llm.active_route ? `${llm.active_route} (${llm.model ?? "default"})` : "Offline deterministic"}</span></li>
            <li className="flex justify-between"><span className="text-fg-muted">Completed runs</span><span className="text-fg">{st.dispatcher.completed}</span></li>
            <li className="flex justify-between"><span className="text-fg-muted">Queued</span><span className="text-fg">{st.dispatcher.queued}</span></li>
          </ul>
        </Panel>
      </div>

      <div className="mt-4">
        <Panel title="Investigation history" icon={Bot} pad={false}>
          <Table dense head={["Run", "Trigger", "Alarm", "Engine", "Status", "Confidence", "Conclusion", "Started"]} empty="No investigations yet">
            {runs.map((r) => (
              <tr key={r.id} className="transition hover:bg-ink-800/60">
                <Td mono><Link to={`/agent/runs/${r.id}`} className="text-brand hover:underline">{shortId(r.id)}</Link></Td>
                <Td>{r.trigger}</Td>
                <Td mono>{r.alarm_id ? <Link className="hover:underline" to={`/alarms/${r.alarm_id}`}>#{shortId(r.alarm_id)}</Link> : "—"}</Td>
                <Td className="text-fg-muted">{r.engine}</Td>
                <Td><StateBadge s={r.status} /></Td>
                <Td>{r.confidence ? <StateBadge s={r.confidence} /> : "—"}</Td>
                <Td className="max-w-[360px] truncate text-fg-muted">{r.conclusion ?? r.error ?? "—"}</Td>
                <Td className="text-fg-muted">{ago(r.started_at)}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
      </div>
    </div>
  );
}
