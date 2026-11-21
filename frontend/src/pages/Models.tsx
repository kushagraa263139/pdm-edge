import { CheckCircle2, Cpu, FileCheck2, GitCompare, History, ShieldAlert, XCircle } from "lucide-react";
import { useMemo } from "react";
import { C, Chart, axis, base } from "../components/Chart";
import { Badge, KV, PageHeader, Panel, Spinner, Table, Td, cx } from "../components/ui";
import { useLive } from "../lib/events";
import { MODEL_LABEL, fmtDate, fmtNum, fmtTs } from "../lib/format";

const DET_LABEL: Record<string, string> = {
  "V1-IF-default": "Isolation Forest (shipped, thr 0)",
  "V1-IF-cal": "Isolation Forest (train-calibrated thr)",
  "KURT-z": "Kurtosis z-score",
  "V2-A": "Envelope model (train baseline)",
  "V2-B": "Envelope (commissioning baseline)",
};

export default function Models() {
  const { data: m } = useLive<any>("/models", ["recording", "governance"]);
  const { data: hist } = useLive<any[]>("/telemetry/history?limit=300", ["recording"]);
  if (!m) return <Spinner />;
  const ev = m.frozen_evaluation;

  return (
    <div>
      <PageHeader kicker="ML monitoring" title="Primary and shadow models"
        subtitle="Both models score every valid recording. Only the primary model drives the alarm system; the shadow is recorded for comparison and rollback." />

      <div className="grid gap-4 lg:grid-cols-2">
        <EngineCard e={m.primary} role="PRIMARY" />
        {m.shadows.map((s: any) => <EngineCard key={s.name} e={s} role="SHADOW" />)}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.7fr_1fr]">
        <Panel title="Live score comparison" icon={GitCompare} subtitle="Each score divided by its own threshold: above 1.0 = that model's anomaly decision">
          {hist ? <Compare rows={hist} /> : <Spinner />}
        </Panel>
        <Panel title="Live decision agreement" icon={GitCompare} subtitle={`${m.live_agreement.n} recordings scored by both models in this database`}>
          <Agreement a={m.live_agreement} />
        </Panel>
      </div>

      {ev && (
        <div className="mt-4">
          <Panel title="Frozen evaluation · SCA Case 4" icon={FileCheck2}
            subtitle="Pre-registered protocol v2 (docs/ml_protocol_v2.md). Training-independent but not blind; ONE inner-race fault episode on ONE bearing; no generalisation claim."
            pad={false}>
            <Table head={["Detector", "TP", "FP", "FN", "TN", "Recall", "Specificity", "Precision", "F1", "ROC-AUC", "False-alarm episodes", "Detection delay"]}>
              {Object.entries(ev.E_all).map(([k, r]: [string, any]) => (
                <tr key={k} className={cx(k === "V2-A" && "bg-brand/[0.04]")}>
                  <Td><span className={k === "V2-A" ? "font-medium text-brand" : "text-fg"}>{DET_LABEL[k] ?? k}</span></Td>
                  <Td mono>{r.TP}</Td><Td mono>{r.FP}</Td><Td mono>{r.FN}</Td><Td mono>{r.TN}</Td>
                  <Td mono>{fmtNum(r.recall, 3)}</Td><Td mono>{fmtNum(r.specificity, 3)}</Td><Td mono>{fmtNum(r.precision, 3)}</Td>
                  <Td mono>{fmtNum(r.f1, 3)}</Td><Td mono>{fmtNum(r.roc_auc, 3)}</Td>
                  <Td mono>{ev.alarm_level[k]?.false_alarm_episodes ?? "—"}</Td>
                  <Td mono>{ev.alarm_level[k]?.detection_delay_recordings ?? "—"}</Td>
                </tr>
              ))}
            </Table>
            <div className="grid gap-4 border-t border-ink-700/70 p-4 md:grid-cols-3">
              <KV cols={2} items={[["Fault attribution (V2-A)", JSON.stringify(ev.attribution_on_detected_faults?.["V2-A"] ?? {})],
                ["Envelope latency", `${fmtNum(ev.cpu_benchmark?.v2_signal_to_score_ms_mean, 1)} ms mean`]]} />
              <KV cols={2} items={[["Envelope artifact", `${(ev.cpu_benchmark?.v2_artifact_bytes / 1024).toFixed(1)} KB JSON`],
                ["IF artifact", `${(ev.cpu_benchmark?.v1_artifact_bytes / 1048576).toFixed(2)} MB joblib`]]} />
              <div className="flex items-start gap-2 rounded-lg border border-warn/30 bg-warn/5 p-3 text-xs text-fg-muted">
                <ShieldAlert size={15} className="mt-0.5 shrink-0 text-warn" />
                Margin between highest normal and lowest fault score is thin (4.65 vs 4.91). Two false alarms occurred 1 and 4 days before the labelled onset; they remain counted as false alarms.
              </div>
            </div>
          </Panel>
        </div>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        {m.validation_report && (
          <Panel title="OPC UA pipeline validation (promotion gate)" icon={FileCheck2} subtitle={m.validation_report.summary}>
            <ul className="grid gap-2 sm:grid-cols-2">
              {Object.entries(m.validation_report.checks).map(([k, v]) => (
                <li key={k} className="flex items-center gap-2 text-sm">
                  {v ? <CheckCircle2 size={15} className="text-ok" /> : <XCircle size={15} className="text-crit" />}
                  <span className="text-fg-muted">{k.replace(/_/g, " ")}</span>
                </li>
              ))}
            </ul>
            <div className="mt-3 text-xs text-fg-faint">
              Score parity: envelope max |Δ| {m.validation_report.parity.envelope_max_abs_diff_vs_frozen_eval.toExponential(1)},
              IF max |Δ| {m.validation_report.parity.if_max_abs_diff_vs_shipped.toExponential(1)} · {m.validation_report.note}
            </div>
          </Panel>
        )}
        <Panel title="Model registry history" icon={History} pad={false}>
          <Table dense head={["When", "Primary", "Shadow", "Actor", "Reason"]}>
            {[...m.registry_history].reverse().map((h: any) => (
              <tr key={h.id}>
                <Td mono>{fmtTs(h.created_at)}</Td>
                <Td>{MODEL_LABEL[h.details.primary] ?? h.details.primary}</Td>
                <Td className="text-fg-muted">{h.details.shadows.map((s: string) => MODEL_LABEL[s] ?? s).join(", ")}</Td>
                <Td className="max-w-[180px] truncate text-fg-muted">{h.actor}</Td>
                <Td className="max-w-[260px] truncate text-fg-muted">{h.details.reason}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
      </div>
    </div>
  );
}

function EngineCard({ e, role }: { e: any; role: string }) {
  const primary = role === "PRIMARY";
  return (
    <section className={cx("relative overflow-hidden rounded-xl border p-5 shadow-panel animate-fadein",
      primary ? "border-brand/40 bg-gradient-to-br from-brand/[0.08] to-ink-850" : "border-ink-700 bg-ink-850/80")}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Cpu size={16} className={primary ? "text-brand" : "text-fg-faint"} />
            <span className="text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-faint">{role}</span>
          </div>
          <div className="mt-1 text-lg font-semibold text-fg">{MODEL_LABEL[e.name] ?? e.name}</div>
        </div>
        {primary ? <Badge tone="brand" dot>Controls alarm system</Badge> : <Badge tone="muted">Shadow · no alarm authority</Badge>}
      </div>
      <div className="mt-4">
        <KV cols={4} items={[["Version", e.version], ["Contract", e.contract_version], ["Threshold", fmtNum(e.threshold, 4)],
          ["Baseline", e.baseline_version ?? "fixed (training)"]]} />
      </div>
      <p className="mt-3 text-xs text-fg-muted">
        {e.name === "OrderEnvelopeHealthModel"
          ? "Order-normalised envelope SNR at BPFI/BPFO/BSF across a fixed 7-band filter bank; robust z vs the active baseline; threshold from out-of-fold training scores."
          : "4 time-domain features (RMS, kurtosis, crest factor, peak-to-peak); score = −decision_function; threshold 0. Original baseline, kept unchanged for comparison."}
      </p>
    </section>
  );
}

function Compare({ rows }: { rows: any[] }) {
  const option = useMemo(() => {
    const p = rows.filter((r) => r.primary && r.shadow);
    const prim = p[0]?.primary?.model, sh = p[0]?.shadow?.model;
    const norm = (x: any) => {
      if (!x) return null;
      if (x.threshold > 0) return x.score / x.threshold;
      return 1 + x.score * 10; // IF: threshold 0 -> decision at 1.0; scaled for display only
    };
    return base({
      xAxis: { type: "category", data: p.map((r) => fmtDate(r.original_timestamp)), ...axis({ boundaryGap: false, splitLine: { show: false } }) },
      yAxis: { type: "value", name: "score / threshold", ...axis() },
      series: [
        { name: `${MODEL_LABEL[prim] ?? prim} (primary)`, type: "line", showSymbol: false, lineStyle: { width: 2, color: C.brand }, itemStyle: { color: C.brand }, data: p.map((r) => norm(r.primary)),
          markLine: { silent: true, symbol: "none", lineStyle: { color: C.crit, type: "dashed" }, label: { formatter: "decision", color: C.crit, position: "insideEndTop" }, data: [{ yAxis: 1 }] } },
        { name: `${MODEL_LABEL[sh] ?? sh} (shadow)`, type: "line", showSymbol: false, lineStyle: { width: 1.4, color: C.warn, type: "dotted" }, itemStyle: { color: C.warn }, data: p.map((r) => norm(r.shadow)) },
      ],
    });
  }, [rows]);
  if (!rows.some((r) => r.primary && r.shadow)) return <div className="py-12 text-center text-sm text-fg-faint">No recordings scored by both models yet</div>;
  return (
    <>
      <Chart option={option} height={260} />
      <p className="mt-1 text-[11px] text-fg-faint">Isolation Forest has threshold 0; its curve is shown as 1 + 10·score so that 1.0 is also its decision line (display transform only).</p>
    </>
  );
}

function Agreement({ a }: { a: any }) {
  const cell = (label: string, v: number, tone: string) => (
    <div className={cx("rounded-lg border p-3 text-center", tone)}>
      <div className="font-mono text-2xl font-semibold tabular-nums">{v}</div>
      <div className="mt-0.5 text-[11px] uppercase tracking-wider text-fg-faint">{label}</div>
    </div>
  );
  return (
    <div>
      <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-2 text-xs">
        <span />
        <span className="text-center text-fg-faint">Shadow anomaly</span>
        <span className="text-center text-fg-faint">Shadow normal</span>
        <span className="pr-1 text-right text-fg-faint">Primary<br />anomaly</span>
        {cell("both anomalous", a.both_anomalous, "border-crit/30 bg-crit/5 text-crit")}
        {cell("primary only", a.primary_only, "border-brand/30 bg-brand/5 text-brand")}
        <span className="pr-1 text-right text-fg-faint">Primary<br />normal</span>
        {cell("shadow only", a.shadow_only, "border-warn/30 bg-warn/5 text-warn")}
        {cell("both normal", a.both_normal, "border-ok/30 bg-ok/5 text-ok")}
      </div>
      <p className="mt-3 text-xs text-fg-muted">Agreement {a.n ? fmtNum((a.both_anomalous + a.both_normal) / a.n, 2) : "—"}. Disagreements are expected: the shadow responds to overall energy, the primary to defect-order periodicity.</p>
    </div>
  );
}
