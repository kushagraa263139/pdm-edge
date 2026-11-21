import { AlertTriangle, Bot, CheckCircle2, Cpu, Database, KeyRound, Network, Radio, ScrollText } from "lucide-react";
import { Badge, KV, PageHeader, Panel, Spinner, Table, Td } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, ago, fmtNum, fmtTs } from "../lib/format";

export default function System() {
  const { data: s } = useLive<any>("/system", ["status", "error", "recording"], 15000);
  if (!s) return <Spinner />;
  const rt = s.runtime;
  const card = (title: string, Icon: any, ok: boolean, items: [string, any][]) => (
    <Panel title={title} icon={Icon} actions={ok ? <Badge tone="ok" dot>Healthy</Badge> : <Badge tone="crit" dot>Attention</Badge>}>
      <KV cols={2} items={items} />
    </Panel>
  );
  return (
    <div>
      <PageHeader kicker="System monitoring" title="System" subtitle="Runtime health of the simulator, OPC UA link, edge pipeline, agent worker and database." />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {card("OPC UA", Network, rt.opcua.server_running && rt.opcua.client_connected, [
          ["Endpoint", rt.opcua.endpoint], ["Server", rt.opcua.server_running ? "running" : "down"], ["Edge client", rt.opcua.client_connected ? "connected" : "disconnected"],
          ["Last snapshot seq", rt.opcua.last_sequence ?? "—"], ["Reconnect attempts", rt.opcua.reconnect_attempts], ["Security", rt.opcua.security]])}
        {card("Sensor simulator", Radio, true, [
          ["Source", rt.data_source.kind], ["Replay", rt.replay.running ? "running" : "paused"], ["Mode", rt.replay.mode],
          ["Position", `${rt.replay.position}/${rt.replay.total}`], ["Interval", `${rt.replay.interval_s} s`], ["Pending test faults", rt.replay.pending_test_faults.length]])}
        {card("Edge pipeline", Cpu, true, [
          ["Processed", rt.edge.processed], ["Rejected (invalid)", rt.edge.invalid], ["Avg processing", rt.edge.avg_processing_ms ? `${fmtNum(rt.edge.avg_processing_ms, 1)} ms` : "—"],
          ["Primary", MODEL_LABEL[rt.edge.primary_model] ?? rt.edge.primary_model], ["Shadow", rt.edge.shadow_models.map((m: string) => MODEL_LABEL[m] ?? m).join(", ")],
          ["Started", ago(rt.started_at)]])}
        {card("Agent worker", Bot, rt.agent.failed === 0, [
          ["Mode", rt.agent.background ? "background thread" : "synchronous"], ["Busy", rt.agent.busy ? "yes" : "no"], ["Queued", rt.agent.queued],
          ["Completed", rt.agent.completed], ["Failed", rt.agent.failed]])}
        {card("Database", Database, s.database.ok, [
          ["Reachable", String(s.database.reachable)], ["Size", s.database.size_bytes ? `${fmtNum(s.database.size_bytes / 1048576, 2)} MB` : "—"],
          ["Path", <span title={s.database.path}>{s.database.path.split(/[\\/]/).slice(-2).join("/")}</span>],
          ...Object.entries(s.database.tables).slice(0, 5).map(([k, v]) => [k, v] as [string, any])])}
        {card("External LLM", KeyRound, true, [
          ["Enabled flag", String(s.llm.external_llm_enabled)], ["Provider", s.llm.provider], ["Active route", s.llm.active_route ?? "none (offline)"],
          ["Gemini key", s.llm.gemini_key_configured ? "configured" : "not set"], ["OpenAI key", s.llm.openai_key_configured ? "configured" : "not set"]])}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Panel title="Recent runtime errors" icon={AlertTriangle} pad={false} subtitle="In-memory (available even if the database fails)">
          <Table dense head={["When", "Component", "Message"]} empty={<span className="inline-flex items-center gap-1.5 text-ok"><CheckCircle2 size={14} />No errors since start</span>}>
            {rt.errors_recent.map((e: any, i: number) => (
              <tr key={i}><Td mono>{fmtTs(e.ts)}</Td><Td><Badge tone="crit">{e.component}</Badge></Td><Td className="max-w-[520px] whitespace-normal text-fg-muted">{e.message}</Td></tr>
            ))}
          </Table>
        </Panel>
        <Panel title="System log" icon={ScrollText} pad={false} subtitle="Persisted in system_logs">
          <Table dense head={["When", "Component", "Level", "Message"]} empty="No log entries">
            {s.logs.map((l: any) => (
              <tr key={l.id}><Td mono>{l.timestamp}</Td><Td>{l.component}</Td><Td><Badge tone={l.level === "ERROR" ? "crit" : "warn"}>{l.level}</Badge></Td>
                <Td className="max-w-[460px] whitespace-normal text-fg-muted">{l.message}</Td></tr>
            ))}
          </Table>
        </Panel>
      </div>
      <div className="mt-4">
        <Panel title="Database tables" icon={Database}>
          <KV cols={4} items={Object.entries(s.database.tables).map(([k, v]) => [k, String(v)] as [string, string])} />
        </Panel>
      </div>
    </div>
  );
}

