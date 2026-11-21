export const fmtNum = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toFixed(d);

export const fmtTs = (s?: string | null) => {
  if (!s) return "—";
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
};

export const fmtDate = (s?: string | null) => {
  if (!s) return "—";
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "2-digit" });
};

export const ago = (s?: string | null) => {
  if (!s) return "—";
  const sec = (Date.now() - new Date(s).getTime()) / 1000;
  if (sec < 60) return `${Math.max(0, Math.round(sec))}s ago`;
  if (sec < 3600) return `${Math.round(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.round(sec / 3600)}h ago`;
  return `${Math.round(sec / 86400)}d ago`;
};

export const shortId = (s?: string | null) => (s ? s.replace(/^(alm|rec|run|bl|mnt|evt)_/, "").slice(0, 8) : "—");

export const MODEL_LABEL: Record<string, string> = {
  OrderEnvelopeHealthModel: "Envelope health model",
  IsolationForest: "Isolation Forest",
};

export const ORDER_LABEL: Record<string, string> = {
  BPFI: "Inner race",
  BPFO: "Outer race",
  BSF: "Rolling element",
  FTF: "Cage",
};
