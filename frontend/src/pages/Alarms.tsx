import { BellRing } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, PageHeader, Panel, SeverityBadge, Spinner, StateBadge, Table, Tabs, Td } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, ago, fmtDate, fmtNum, shortId } from "../lib/format";

type F = "active" | "RESOLVED" | "CLOSED" | "all";

export default function Alarms() {
  const { data } = useLive<any[]>("/alarms", ["alarm", "recording"]);
  const [f, setF] = useState<F>("active");
  const [type, setType] = useState<"all" | "BEARING_CONDITION" | "SENSOR_DATA_QUALITY">("all");
  if (!data) return <Spinner />;
  const rows = data.filter((a) =>
    (f === "all" || (f === "active" ? ["OPEN", "ACKNOWLEDGED"].includes(a.state) : a.state === f)) && (type === "all" || a.alarm_type === type));
  const n = (s: string[]) => data.filter((a) => s.includes(a.state)).length;

  return (
    <div>
      <PageHeader kicker="Alarm management" title="Alarms"
        subtitle="Persistent alarm episodes. Opened on 2 of the last 3 valid detections, resolved only after 5 consecutive valid normal recordings, closed by an engineer with a written justification." />
      <Panel pad={false}
        title={<span className="flex items-center gap-3"><BellRing size={15} className="text-brand" />Alarm episodes</span>}
        actions={
          <div className="flex flex-wrap gap-2">
            <Tabs value={type} onChange={setType} items={[{ id: "all", label: "All types" }, { id: "BEARING_CONDITION", label: "Bearing" }, { id: "SENSOR_DATA_QUALITY", label: "Sensor data quality" }]} />
            <Tabs value={f} onChange={setF} items={[
              { id: "active", label: `Active (${n(["OPEN", "ACKNOWLEDGED"])})` }, { id: "RESOLVED", label: `Resolved (${n(["RESOLVED"])})` },
              { id: "CLOSED", label: `Closed (${n(["CLOSED"])})` }, { id: "all", label: `All (${data.length})` }]} />
          </div>
        }>
        <Table head={["Alarm", "Type", "State", "Severity (max)", "First measured", "Last measured", "Detections", "Reopened", "Acknowledged", "Model"]}
          empty="No alarms in this view">
          {rows.map((a) => (
            <tr key={a.id} className="transition hover:bg-ink-800/60">
              <Td mono><Link to={`/alarms/${a.id}`} className="text-brand hover:underline">#{shortId(a.id)}</Link></Td>
              <Td>{a.alarm_type === "BEARING_CONDITION" ? "Bearing condition" : <Badge tone="warn">Sensor data quality</Badge>}</Td>
              <Td><StateBadge s={a.state} /></Td>
              <Td><SeverityBadge s={a.severity} /> {a.max_severity !== a.severity && <span className="text-xs text-fg-faint">({a.max_severity})</span>}</Td>
              <Td mono>{fmtDate(a.first_measurement_ts)}</Td>
              <Td mono>{fmtDate(a.last_measurement_ts)}</Td>
              <Td mono>{a.n_detections}/{a.n_observations}</Td>
              <Td mono>{a.reopen_count || 0}</Td>
              <Td className="text-fg-muted">{a.acknowledged_by ? `${a.acknowledged_by} · ${ago(a.acknowledged_at)}` : "—"}</Td>
              <Td className="text-fg-muted">{a.model_name ? `${MODEL_LABEL[a.model_name] ?? a.model_name}` : "—"} {a.peak_score ? <span className="font-mono text-[11px] text-fg-faint">peak {fmtNum(a.peak_score)}</span> : null}</Td>
            </tr>
          ))}
        </Table>
      </Panel>
    </div>
  );
}
