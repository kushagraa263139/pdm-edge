import { BookOpen, Bot, KeyRound, ListChecks, Search, ShieldCheck, Wrench } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Input, PageHeader, Panel, SeverityBadge, Spinner, StateBadge, Table, Tabs, Td } from "../components/ui";
import { api } from "../lib/api";
import { useLive } from "../lib/events";
import { ago, fmtNum, shortId } from "../lib/format";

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
      <PageHeader kicker="Agentic maintenance assistant" title="Maintenance agent"
        subtitle="Investigates alarm transitions autonomously with read-only tools, retrieves maintenance knowledge, verifies its draft, and escalates uncertain cases. Engineers authorise all maintenance work."
        actions={llm.active_route
          ? <Badge tone="warn" dot>External LLM enabled · {llm.active_route}</Badge>
          : <Badge tone="ok" dot>Offline engine · no external calls</Badge>} />

      <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <Panel title="Recommendations" icon={ListChecks} pad={false}
          actions={<Tabs value={tab} onChange={setTab} items={[{ id: "open", label: "Open" }, { id: "all", label: `All (${recs.length})` }]} />}>
          <div className="divide-y divide-ink-700/60">
            {shown.length === 0 && <div className="p-8 text-center text-sm text-fg-faint">No recommendations in this view</div>}
            {shown.map((r) => (
              <Link key={r.id} to={`/recommendations/${r.id}`} className="block px-4 py-3.5 transition hover:bg-ink-800/60">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge s={r.priority} /><StateBadge s={r.status} />
                  <Badge tone={r.confidence === "HIGH" ? "ok" : r.confidence === "LOW" ? "crit" : "warn"}>Confidence {r.confidence ?? "—"}</Badge>
                  {r.requires_engineer_review && <Badge tone="high">Escalated for review</Badge>}
                  <span className="ml-auto font-mono text-[11px] text-fg-faint">#{shortId(r.id)} · v{r.version} · {r.source} · {ago(r.created_at)}</span>
                </div>
                <p className="mt-2 text-sm text-fg-muted">{r.summary}</p>
              </Link>
            ))}
          </div>
        </Panel>

        <div className="grid content-start gap-4">
          <Panel title="Engine & data boundary" icon={KeyRound}>
            <ul className="space-y-2 text-sm">
              <li className="flex justify-between"><span className="text-fg-muted">Mode</span><span className="text-fg">{llm.active_route ? `External (${llm.active_route})` : "Offline deterministic"}</span></li>
              <li className="flex justify-between"><span className="text-fg-muted">EXTERNAL_LLM_ENABLED</span><span className="font-mono text-fg">{String(llm.external_llm_enabled)}</span></li>
              <li className="flex justify-between"><span className="text-fg-muted">LLM_PROVIDER</span><span className="font-mono text-fg">{llm.provider}</span></li>
              <li className="flex justify-between"><span className="text-fg-muted">Worker</span><span className="text-fg">{st.dispatcher.completed} done · {st.dispatcher.failed} failed · {st.dispatcher.queued} queued</span></li>
            </ul>
            <p className="mt-3 text-xs text-fg-faint">Sensor data leaves the edge only when the enable flag, an explicit provider and an API key are all set.</p>
          </Panel>
          <Panel title="Authority" icon={ShieldCheck}>
            <AuthList title="Autonomous" tone="ok" items={st.permitted_autonomous_actions} />
            <AuthList title="Requires engineer" tone="warn" items={st.requires_engineer} />
            <AuthList title="Never" tone="crit" items={st.never} />
          </Panel>
        </div>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.5fr_1fr]">
        <Panel title="Investigation history" icon={Bot} pad={false}>
          <Table dense head={["Run", "Trigger", "Alarm", "Engine", "Status", "Confidence", "Tools", "Conclusion", "Started"]} empty="No investigations yet">
            {runs.map((r) => (
              <tr key={r.id} className="transition hover:bg-ink-800/60">
                <Td mono><Link to={`/agent/runs/${r.id}`} className="text-brand hover:underline">{shortId(r.id)}</Link></Td>
                <Td>{r.trigger}</Td>
                <Td mono>{r.alarm_id ? <Link className="hover:underline" to={`/alarms/${r.alarm_id}`}>#{shortId(r.alarm_id)}</Link> : "—"}</Td>
                <Td className="text-fg-muted">{r.engine}</Td>
                <Td><StateBadge s={r.status} /></Td>
                <Td>{r.confidence ? <StateBadge s={r.confidence} /> : "—"}</Td>
                <Td mono>{r.n_tools}</Td>
                <Td className="max-w-[320px] truncate text-fg-muted">{r.conclusion ?? r.error ?? "—"}</Td>
                <Td className="text-fg-muted">{ago(r.started_at)}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
        <div className="grid min-w-0 content-start gap-4">
          <Panel title="Tools (read-only)" icon={Wrench} pad={false}>
            <ul className="divide-y divide-ink-700/60">
              {st.tools.map((t: any) => (
                <li key={t.name} className="px-4 py-2.5">
                  <div className="flex items-center gap-2"><span className="font-mono text-xs text-fg">{t.name}</span><Badge tone="ok">{t.permission}</Badge></div>
                  <div className="mt-0.5 text-xs text-fg-faint">{t.description}</div>
                </li>
              ))}
            </ul>
          </Panel>
          <KbSearch docs={st.knowledge_documents} />
        </div>
      </div>
    </div>
  );
}

function AuthList({ title, tone, items }: { title: string; tone: "ok" | "warn" | "crit"; items: string[] }) {
  return (
    <div className="mb-3 last:mb-0">
      <Badge tone={tone}>{title}</Badge>
      <ul className="mt-1.5 space-y-1 text-xs text-fg-muted">{items.map((i) => <li key={i}>· {i}</li>)}</ul>
    </div>
  );
}

function KbSearch({ docs }: { docs: [string, string][] }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any[] | null>(null);
  const go = () => q.trim() && api.get(`/knowledge/search?q=${encodeURIComponent(q)}`).then(setRes);
  return (
    <Panel title="Maintenance knowledge" icon={BookOpen} subtitle={`${docs.length} curated documents · BM25 retrieval, offline`}>
      <div className="flex gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} placeholder="e.g. outer race indentation" />
        <button onClick={go} className="rounded-lg bg-ink-750 px-3 text-fg-muted ring-1 ring-ink-600 hover:text-fg"><Search size={15} /></button>
      </div>
      <div className="mt-3 space-y-2">
        {(res ?? []).map((r) => (
          <div key={r.doc_id + r.section} className="rounded-lg border border-ink-700 bg-ink-900/60 p-3">
            <div className="flex items-center justify-between text-xs"><span className="font-medium text-fg">{r.title} · {r.section}</span><span className="font-mono text-fg-faint">{fmtNum(r.score, 2)}</span></div>
            <p className="mt-1 line-clamp-4 whitespace-pre-line text-xs text-fg-muted">{r.text}</p>
          </div>
        ))}
        {res && res.length === 0 && <div className="text-xs text-fg-faint">No matching sections.</div>}
        {!res && <ul className="space-y-0.5 text-xs text-fg-faint">{docs.map(([id, t]) => <li key={id}>· {t}</li>)}</ul>}
      </div>
    </Panel>
  );
}
