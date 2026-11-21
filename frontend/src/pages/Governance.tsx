import { Database, GitPullRequest, History, Layers, RotateCcw, ShieldCheck, Wrench } from "lucide-react";
import { useState } from "react";
import { ActionFeedback, SignedBy, useAction } from "../components/ActionForm";
import { Badge, Button, Field, Input, KV, PageHeader, Panel, Select, Spinner, StateBadge, Table, Td, Textarea } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, fmtNum, fmtTs, shortId } from "../lib/format";

export default function Governance() {
  const { data: g, reload } = useLive<any>("/governance", ["governance", "agent_run"]);
  if (!g) return <Spinner />;
  const active = g.baselines.find((b: any) => b.status === "ACTIVE");

  return (
    <div>
      <PageHeader kicker="Baseline & model governance" title="Governance"
        subtitle="Baselines change only through verified maintenance, sufficient healthy data, a quality check and approval by a second person. Every step is in the append-only governance log." />

      <div className="grid gap-4 xl:grid-cols-[1fr_1fr]">
        <Panel title="Active baseline" icon={Layers}>
          {active ? (
            <>
              <div className="flex items-center gap-2"><span className="font-mono text-sm text-fg">{active.id}</span><StateBadge s="ACTIVE" /></div>
              <p className="mt-1 text-xs text-fg-muted">{active.source}</p>
              <div className="mt-4"><KV cols={3} items={[["Recordings", active.n_recordings], ["Approved by", active.approved_by], ["Created", fmtTs(active.created_at)],
                ["SHA-256", <span title={active.artifact_sha256}>{active.artifact_sha256.slice(0, 16)}…</span>], ["Parent", active.parent_version ?? "—"],
                ["Maintenance", active.maintenance_id ?? "—"]]} /></div>
            </>
          ) : <div className="text-sm text-crit">No active baseline</div>}
          <div className="mt-4 rounded-lg border border-ink-700 bg-ink-900/60 p-3 text-xs text-fg-muted">
            Policy: at least <span className="text-fg">{g.baseline_policy.min_recordings}</span> valid post-maintenance recordings outside alarm episodes;
            out-of-fold false-alarm rate ≤ <span className="text-fg">{fmtNum(g.baseline_policy.max_oof_false_alarm_rate * 100, 0)} %</span>; the proposer cannot approve.
          </div>
        </Panel>
        <ModelRoles roles={g.roles} reportOk={g.validation_report_available} reload={reload} />
      </div>

      <div className="mt-4">
        <Panel title="Baseline versions" icon={Database} pad={false}>
          <Table head={["Version", "Status", "Recordings", "QC false-alarm rate", "Created by", "Approved by", "Maintenance", "Created", "Actions"]}>
            {[...g.baselines].reverse().map((b: any) => <BaselineRow key={b.id} b={b} reload={reload} />)}
          </Table>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.3fr_1fr]">
        <Panel title="Maintenance records" icon={Wrench} pad={false}>
          <Table head={["Record", "Type", "Performed (timeline)", "Status", "Reported by", "Verified by", "Alarm", "Actions"]} empty="No maintenance recorded">
            {g.maintenance.map((m: any) => <MaintenanceRow key={m.id} m={m} reload={reload} />)}
          </Table>
        </Panel>
        <RecordMaintenance reload={reload} />
      </div>

      <div className="mt-4">
        <Panel title="Governance audit log" icon={History} pad={false} subtitle="Append-only: maintenance, baselines and model roles">
          <Table dense head={["When", "Entity", "ID", "Event", "Actor", "Details"]}>
            {g.events.map((e: any) => (
              <tr key={e.id}>
                <Td mono>{fmtTs(e.created_at)}</Td><Td><Badge tone="muted">{e.entity_type}</Badge></Td>
                <Td mono>{e.entity_id}</Td><Td>{e.event_type}</Td><Td className="max-w-[220px] truncate text-fg-muted">{e.actor}</Td>
                <Td className="max-w-[420px] truncate font-mono text-[11px] text-fg-faint">{JSON.stringify(e.details)}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
      </div>
    </div>
  );
}

function BaselineRow({ b, reload }: { b: any; reload: () => void }) {
  const act = useAction();
  const [text, setText] = useState("");
  const q = b.quality;
  return (
    <>
      <tr>
        <Td mono>{b.id}</Td><Td><StateBadge s={b.status} /></Td><Td mono>{b.n_recordings}</Td>
        <Td mono>{q && typeof q === "object" ? `${fmtNum(q.oof_false_alarm_rate * 100, 1)} % ${q.passed ? "✓" : "✗"}` : "—"}</Td>
        <Td className="text-fg-muted">{b.created_by}</Td><Td className="max-w-[200px] truncate text-fg-muted">{b.approved_by ?? "—"}</Td>
        <Td mono>{b.maintenance_id ?? "—"}</Td><Td mono>{fmtTs(b.created_at)}</Td>
        <Td>
          {(b.status === "CANDIDATE" || b.status === "RETIRED") && (
            <div className="flex items-center gap-1.5">
              <Input className="!w-44 !py-1 text-xs" placeholder={b.status === "RETIRED" ? "Rollback reason (≥10 chars)" : "Comment / reason"} value={text} onChange={(e) => setText(e.target.value)} />
              {b.status === "CANDIDATE" && <>
                <Button size="sm" variant="primary" busy={act.busy} onClick={() => act.run(`/baselines/${b.id}/approve`, { comment: text }, "Baseline activated.", reload)}>Approve</Button>
                <Button size="sm" variant="danger" busy={act.busy} onClick={() => act.run(`/baselines/${b.id}/decline`, { reason: text }, "Declined.", reload)}>Decline</Button>
              </>}
              {b.status === "RETIRED" && <Button size="sm" icon={RotateCcw} busy={act.busy} onClick={() => act.run(`/baselines/${b.id}/rollback`, { reason: text }, "Rolled back.", reload)}>Roll back</Button>}
            </div>
          )}
        </Td>
      </tr>
      {(act.error || act.done) && <tr><td colSpan={9} className="px-3 pb-2"><ActionFeedback error={act.error} done={act.done} /></td></tr>}
    </>
  );
}

function MaintenanceRow({ m, reload }: { m: any; reload: () => void }) {
  const act = useAction();
  return (
    <>
      <tr>
        <Td mono>{shortId(m.id)}</Td><Td>{m.maintenance_type.replace(/_/g, " ")}</Td><Td mono>{fmtTs(m.performed_at)}</Td>
        <Td><StateBadge s={m.status} /></Td><Td className="text-fg-muted">{m.reported_by}</Td><Td className="text-fg-muted">{m.verified_by ?? "—"}</Td>
        <Td mono>{m.related_alarm_id ? shortId(m.related_alarm_id) : "—"}</Td>
        <Td>
          <div className="flex gap-1.5">
            {m.status === "REPORTED" && <Button size="sm" variant="primary" busy={act.busy} onClick={() => act.run(`/maintenance/${m.id}/verify`, { comment: "verified on site" }, "Verified.", reload)}>Verify</Button>}
            {m.status === "VERIFIED" && <Button size="sm" icon={GitPullRequest} busy={act.busy} onClick={() => act.run("/baselines/propose", { maintenance_id: m.id }, "Candidate baseline proposed.", reload)}>Propose baseline</Button>}
          </div>
        </Td>
      </tr>
      {(act.error || act.done) && <tr><td colSpan={8} className="px-3 pb-2"><ActionFeedback error={act.error} done={act.done} /></td></tr>}
    </>
  );
}

function RecordMaintenance({ reload }: { reload: () => void }) {
  const act = useAction();
  const [f, setF] = useState({ maintenance_type: "BEARING_REPLACEMENT", performed_at: "", description: "", related_alarm_id: "" });
  return (
    <Panel title="Record maintenance" icon={Wrench} subtitle="Reported work must be verified by a different person before it can drive a baseline change.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Type">
          <Select value={f.maintenance_type} onChange={(e) => setF({ ...f, maintenance_type: e.target.value })}>
            {["BEARING_REPLACEMENT", "REINSTALLATION", "LUBRICATION", "ALIGNMENT", "INSPECTION", "OTHER"].map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
          </Select>
        </Field>
        <Field label="Performed at" hint="On the measurement timeline (ISO 8601)">
          <Input placeholder="2022-01-25T00:00:00" value={f.performed_at} onChange={(e) => setF({ ...f, performed_at: e.target.value })} />
        </Field>
        <div className="sm:col-span-2"><Field label="Related alarm id (optional)"><Input value={f.related_alarm_id} onChange={(e) => setF({ ...f, related_alarm_id: e.target.value })} placeholder="alm_…" /></Field></div>
        <div className="sm:col-span-2"><Field label="Description"><Textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field></div>
      </div>
      <div className="mt-3 flex items-center justify-between">
        <SignedBy />
        <Button variant="primary" busy={act.busy} disabled={!f.performed_at}
          onClick={() => act.run("/maintenance", { ...f, related_alarm_id: f.related_alarm_id || null }, "Maintenance recorded.", reload)}>Record</Button>
      </div>
      <ActionFeedback error={act.error} done={act.done} />
    </Panel>
  );
}

function ModelRoles({ roles, reportOk, reload }: { roles: any; reportOk: boolean; reload: () => void }) {
  const act = useAction();
  const [reason, setReason] = useState("");
  const other = roles.shadows[0];
  return (
    <Panel title="Model registry" icon={ShieldCheck} subtitle="Promotion requires a passing OPC UA validation report for the exact model, contract and baseline.">
      <KV cols={2} items={[["Primary (drives alarms)", MODEL_LABEL[roles.primary] ?? roles.primary], ["Shadow", roles.shadows.map((s: string) => MODEL_LABEL[s] ?? s).join(", ")]]} />
      <p className="mt-2 text-xs text-fg-faint">Last change: {roles.reason}</p>
      <div className="mt-4 space-y-2 rounded-lg border border-ink-700 bg-ink-900/60 p-3">
        <Textarea placeholder="Rollback reason (≥10 characters)" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SignedBy />
          <div className="flex gap-2">
            {other === "OrderEnvelopeHealthModel" && (
              <Button size="sm" busy={act.busy} disabled={!reportOk} title="Gate: outputs/v2/pipeline_validation.json must pass for this exact model, contract and baseline"
                onClick={() => act.run("/models/promote", { name: other }, `${MODEL_LABEL[other]} promoted.`, reload)}>Promote {MODEL_LABEL[other] ?? other}</Button>
            )}
            <Button size="sm" variant="danger" icon={RotateCcw} busy={act.busy}
              onClick={() => act.run("/models/rollback", { name: other, reason }, `Rolled back to ${MODEL_LABEL[other]}.`, reload)}>Roll back to {MODEL_LABEL[other] ?? other}</Button>
          </div>
        </div>
      </div>
      <ActionFeedback error={act.error} done={act.done} />
    </Panel>
  );
}
