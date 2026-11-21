import { Activity, FlaskConical, Gauge, History, Pause, Play, RotateCcw, SkipForward, Waves } from "lucide-react";
import { useMemo, useState } from "react";
import { C, Chart, axis, base } from "../components/Chart";
import { Badge, Button, ErrorNote, Field, KV, PageHeader, Panel, Select, Spinner, StateBadge, Table, Td } from "../components/ui";
import { api } from "../lib/api";
import { useEvents, useLive } from "../lib/events";
import { MODEL_LABEL, ORDER_LABEL, ago, fmtDate, fmtNum, fmtTs } from "../lib/format";

const ORDER_COLOR: Record<string, string> = { BPFI: C.crit, BPFO: C.warn, BSF: C.violet, FTF: C.info };

export default function Live() {
  const { status, refreshStatus } = useEvents();
  const { data: lt } = useLive<any>("/telemetry/latest", ["recording"]);
  const { data: hist } = useLive<any[]>("/telemetry/history?limit=200", ["recording"]);
  const [err, setErr] = useState<string | null>(null);
  const [fault, setFault] = useState("NAN_VALUES");

  const call = async (path: string, body?: unknown) => {
    setErr(null);
    try { await api.post(path, body); refreshStatus(); } catch (e: any) { setErr(e.message); }
  };
  const latest = lt?.latest;
  const rp = status?.replay;

  return (
    <div>
      <PageHeader kicker="Live monitoring" title="Vibration telemetry"
        subtitle={lt?.data_source?.label ?? "Historical replay through the OPC UA simulator"}
        actions={<Badge tone="violet">Historical replay · not a live physical sensor</Badge>} />

      <Panel title="Replay control" icon={Gauge}
        subtitle={`${lt?.data_source?.measurement_period ?? ""}. The simulator publishes over OPC UA; the edge client acquires, validates and scores each snapshot.`}>
        <div className="flex flex-wrap items-end gap-3">
          {rp?.running
            ? <Button icon={Pause} onClick={() => call("/runtime/stop")}>Pause replay</Button>
            : <Button variant="primary" icon={Play} onClick={() => call("/runtime/start")}>Start replay</Button>}
          <Button icon={SkipForward} onClick={() => call("/runtime/step")}>Publish one</Button>
          <Button icon={RotateCcw} variant="ghost" onClick={() => call("/runtime/reset")}>Restart sequence</Button>
          <Field label="Sequence">
            <Select value={rp?.mode ?? "chronological"} onChange={(e) => call("/runtime/config", { mode: e.target.value })}>
              <option value="chronological">Chronological (all 107)</option>
              <option value="transition_demo">Transition (normal → fault)</option>
              <option value="healthy_only">Normal-labelled only</option>
              <option value="faulty_only">Fault-labelled only</option>
            </Select>
          </Field>
          <Field label="Interval">
            <Select value={String(rp?.interval_s ?? 2)} onChange={(e) => call("/runtime/config", { interval_s: Number(e.target.value) })}>
              {[0.5, 1, 2, 5, 10].map((s) => <option key={s} value={s}>{s} s per recording</option>)}
            </Select>
          </Field>
          <div className="ml-auto flex items-end gap-2 rounded-lg border border-dashed border-warn/40 bg-warn/5 p-2">
            <FlaskConical size={15} className="mb-2.5 text-warn" />
            <Field label="Test fault injection">
              <Select value={fault} onChange={(e) => setFault(e.target.value)}>
                <option value="NAN_VALUES">NaN samples</option>
                <option value="FLATLINE">Flat-line sensor</option>
                <option value="SHORT_PAYLOAD">Short payload</option>
                <option value="RPM_ZERO">RPM = 0</option>
              </Select>
            </Field>
            <Button size="sm" onClick={() => call("/runtime/inject", { fault_type: fault, count: 1 })}>Inject next</Button>
            <Button size="sm" onClick={() => call("/runtime/inject", { fault_type: fault, count: 3 })}>×3</Button>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-xs text-fg-muted">
          <span>Position <span className="font-mono text-fg">{rp?.position ?? "—"}/{rp?.total ?? "—"}</span>{rp?.finished && <span className="ml-2 text-warn">end of historical record</span>}</span>
          <span>Last published <span className="font-mono text-fg">{rp?.last_published?.recording_id ?? "—"}</span></span>
          {rp?.pending_test_faults?.length > 0 && <span className="text-warn">Pending test faults: {rp.pending_test_faults.join(", ")}</span>}
        </div>
        <ErrorNote error={err} />
      </Panel>

      {!latest ? (
        <div className="mt-4"><Panel><div className="py-12 text-center text-sm text-fg-faint">Waiting for the first recording. Start the replay or publish one.</div></Panel></div>
      ) : (
        <>
          <div className="mt-4 grid gap-4 xl:grid-cols-[1fr_360px]">
            <Panel title="Waveform" icon={Waves}
              subtitle={`${latest.recording_id} · ${latest.sample_count.toLocaleString()} samples @ ${latest.sampling_rate} Hz · min/max envelope of the demeaned signal`}>
              {latest.waveform ? <Waveform w={latest.waveform} /> : <InvalidNote latest={latest} />}
            </Panel>
            <Panel title="Current recording" icon={Activity}>
              <div className="mb-3 flex flex-wrap items-center gap-2">
                {latest.valid ? <Badge tone="ok" dot>Valid</Badge> : <Badge tone="crit" dot>{latest.validation_status}</Badge>}
                {latest.test_injection && <Badge tone="warn">Test injection: {latest.test_injection}</Badge>}
                <Badge tone="muted">OPC UA {latest.opcua_status}</Badge>
              </div>
              <KV items={[
                ["Measured (original)", fmtTs(latest.measurement_ts)], ["Processed", ago(latest.processed_at)],
                ["Shaft speed", `${fmtNum(latest.rpm, 1)} rpm`], ["Snapshot seq", latest.sequence_number],
                ["Publish → scored", latest.latency_ms ? `${fmtNum(latest.latency_ms, 0)} ms` : "—"], ["Data quality", latest.data_quality],
              ]} />
              {latest.features && (
                <div className="mt-4 grid grid-cols-2 gap-2">
                  {[["RMS", latest.features.RMS, "m/s²"], ["Kurtosis", latest.features.Kurtosis, ""], ["Crest factor", latest.features.Crest_Factor, ""],
                    ["Peak-to-peak", latest.features.Peak_to_Peak, "m/s²"]].map(([k, v, u]) => (
                    <div key={k as string} className="rounded-lg border border-ink-700 bg-ink-900/60 px-3 py-2">
                      <div className="text-[10px] uppercase tracking-wider text-fg-faint">{k}</div>
                      <div className="font-mono text-sm text-fg">{fmtNum(v as number, 3)} <span className="text-[11px] text-fg-faint">{u}</span></div>
                    </div>
                  ))}
                </div>
              )}
              {latest.primary && <ModelLine label="Primary" r={latest.primary} score={latest.primary.anomaly_score} />}
              {latest.shadow?.map((s: any) => <ModelLine key={s.model_name} label="Shadow" r={s} score={s.score} />)}
            </Panel>
          </div>

          {latest.envelope_spectrum && (
            <div className="mt-4">
              <Panel title="Envelope spectrum" icon={Activity}
                subtitle={`Band ${latest.envelope_spectrum.band_hz[0]}–${latest.envelope_spectrum.band_hz[1]} Hz (dominant band for the attributed order). Markers: defect orders ×1–3 at ${fmtNum(latest.envelope_spectrum.shaft_hz, 2)} Hz shaft speed.`}>
                <Spectrum s={latest.envelope_spectrum} />
              </Panel>
            </div>
          )}
        </>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Panel title="Health indicators by fault order" icon={History} subtitle="Robust z-score versus the active baseline (max over the filter bank)">
          {hist ? <HiTrend rows={hist} /> : <Spinner />}
        </Panel>
        <Panel title="Time-domain trend" icon={History} subtitle="RMS and kurtosis per recording">
          {hist ? <TdTrend rows={hist} /> : <Spinner />}
        </Panel>
      </div>

      <div className="mt-4">
        <Panel title="Recent recordings" icon={History} pad={false}>
          <Table dense head={["Recording", "Measured", "RPM", "Validation", "Primary", "Shadow", "Order"]}>
            {(hist ?? []).slice(-25).reverse().map((r) => (
              <tr key={r.recording_id}>
                <Td mono>{r.recording_id}</Td>
                <Td mono>{fmtDate(r.original_timestamp)}</Td>
                <Td mono>{fmtNum(r.rpm, 0)}</Td>
                <Td><StateBadge s={r.validation_status === "VALID" ? "VERIFIED" : "FAILED"} /> {r.validation_status !== "VALID" && <span className="text-[11px] text-fg-faint">{r.validation_status}</span>}</Td>
                <Td mono>{r.primary ? <span className={r.primary.is_anomaly ? "text-crit" : "text-fg"}>{fmtNum(r.primary.score)}</span> : "—"}</Td>
                <Td mono>{r.shadow ? <span className={r.shadow.is_anomaly ? "text-warn" : "text-fg-muted"}>{fmtNum(r.shadow.score, 3)}</span> : "—"}</Td>
                <Td>{r.primary?.is_anomaly ? r.primary?.attribution ?? "—" : "—"}</Td>
              </tr>
            ))}
          </Table>
        </Panel>
      </div>
    </div>
  );
}

function InvalidNote({ latest }: { latest: any }) {
  return (
    <div className="flex h-[260px] flex-col items-center justify-center gap-2 text-center">
      <Badge tone="crit">{latest.validation_status}</Badge>
      <div className="max-w-md text-sm text-fg-muted">{latest.error}</div>
      <div className="text-xs text-fg-faint">Rejected by edge validation; not scored, never counted as normal.</div>
    </div>
  );
}

function ModelLine({ label, r, score }: { label: string; r: any; score: number }) {
  return (
    <div className="mt-3 flex items-center justify-between rounded-lg border border-ink-700 bg-ink-900/60 px-3 py-2 text-xs">
      <div>
        <div className="text-[10px] uppercase tracking-wider text-fg-faint">{label}</div>
        <div className="text-fg">{MODEL_LABEL[r.model_name] ?? r.model_name}</div>
      </div>
      <div className="text-right">
        <div className={`font-mono text-sm ${r.is_anomaly ? "text-crit" : "text-ok"}`}>{fmtNum(score, 3)}</div>
        <div className="text-fg-faint">thr {fmtNum(r.threshold, 3)} · {r.is_anomaly ? "ANOMALY" : "normal"}</div>
      </div>
    </div>
  );
}

function Waveform({ w }: { w: any }) {
  const option = useMemo(() => {
    const n = w.points.length;
    const dt = w.duration_s / n;
    return base({
      grid: { left: 48, right: 12, top: 12, bottom: 30 }, tooltip: { show: false },
      xAxis: { type: "value", min: 0, max: w.duration_s, name: "s", ...axis({ splitLine: { show: false } }) },
      yAxis: { type: "value", name: "m/s²", ...axis() },
      series: [{ type: "line", showSymbol: false, sampling: "lttb", lineStyle: { width: 0.8, color: C.info },
        data: w.points.map((v: number, i: number) => [i * dt, v]), animation: false }],
    });
  }, [w]);
  return <Chart option={option} height={260} />;
}

function Spectrum({ s }: { s: any }) {
  const option = useMemo(() => {
    const ymax = Math.max(...s.amplitude.slice(5));
    return base({
      grid: { left: 52, right: 16, top: 30, bottom: 34 },
      xAxis: { type: "value", min: 0, max: 600, name: "Hz", ...axis({ splitLine: { show: false } }) },
      yAxis: { type: "value", max: ymax * 1.15, name: "amplitude", ...axis() },
      legend: { show: false },
      series: [
        { type: "line", showSymbol: false, lineStyle: { width: 1, color: C.brand }, areaStyle: { color: "rgba(45,212,191,0.08)" },
          data: s.freq_hz.map((f: number, i: number) => [f, s.amplitude[i]]), animation: false,
          markLine: { silent: true, symbol: "none",
            data: s.markers.map((m: any) => ({ xAxis: m.freq_hz, lineStyle: { color: ORDER_COLOR[m.order], type: m.harmonic === 1 ? "solid" : "dashed", width: 1, opacity: 0.75 },
              label: { show: m.harmonic === 1, formatter: m.order, color: ORDER_COLOR[m.order], fontSize: 10, position: "end" } })) } },
      ],
    });
  }, [s]);
  return (
    <>
      <Chart option={option} height={260} />
      <div className="mt-1 flex flex-wrap gap-4 text-[11px] text-fg-muted">
        {Object.entries(ORDER_COLOR).map(([k, c]) => (
          <span key={k} className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4" style={{ background: c }} />{k} · {ORDER_LABEL[k]}</span>
        ))}
        <span className="text-fg-faint">solid = 1×, dashed = 2×/3×</span>
      </div>
    </>
  );
}

function HiTrend({ rows }: { rows: any[] }) {
  const option = useMemo(() => {
    const env = rows.map((r) => (r.primary?.health_indicators ? r.primary : r.shadow?.health_indicators ? r.shadow : null));
    const thr = env.find((e) => e)?.threshold;
    return base({
      xAxis: { type: "category", data: rows.map((r) => fmtDate(r.original_timestamp)), ...axis({ boundaryGap: false, splitLine: { show: false } }) },
      yAxis: { type: "value", name: "z", ...axis() },
      series: (["BPFI", "BPFO", "BSF", "FTF"] as const).map((o) => ({
        name: o, type: "line", showSymbol: false, smooth: 0.2, lineStyle: { width: o === "BPFI" ? 2 : 1.2, color: ORDER_COLOR[o] }, itemStyle: { color: ORDER_COLOR[o] },
        data: env.map((e) => (e?.health_indicators?.[o] ?? null)),
        markLine: o === "BPFI" && thr ? { silent: true, symbol: "none", lineStyle: { color: C.crit, type: "dashed" }, label: { formatter: "threshold", color: C.crit, position: "insideEndTop" }, data: [{ yAxis: thr }] } : undefined,
      })),
    });
  }, [rows]);
  return <Chart option={option} height={240} />;
}

function TdTrend({ rows }: { rows: any[] }) {
  const option = useMemo(() => base({
    xAxis: { type: "category", data: rows.map((r) => fmtDate(r.original_timestamp)), ...axis({ boundaryGap: false, splitLine: { show: false } }) },
    yAxis: [{ type: "value", name: "RMS m/s²", ...axis() }, { type: "value", name: "kurtosis", ...axis({ splitLine: { show: false } }) }],
    grid: { left: 48, right: 48, top: 40, bottom: 30 },
    series: [
      { name: "RMS", type: "line", showSymbol: false, lineStyle: { width: 1.5, color: C.info }, itemStyle: { color: C.info }, data: rows.map((r) => r.rms) },
      { name: "Kurtosis", type: "line", yAxisIndex: 1, showSymbol: false, lineStyle: { width: 1.5, color: C.violet }, itemStyle: { color: C.violet }, data: rows.map((r) => r.kurtosis) },
    ],
  }), [rows]);
  return <Chart option={option} height={240} />;
}
