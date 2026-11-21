import clsx from "clsx";
import { Loader2, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";

export const cx = clsx;

export function Panel({ title, icon: Icon, actions, children, className, pad = true, subtitle }: {
  title?: ReactNode; icon?: LucideIcon; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean; subtitle?: ReactNode;
}) {
  return (
    <section className={cx("min-w-0 rounded-xl border border-ink-700/80 bg-ink-850/80 shadow-panel backdrop-blur-sm animate-fadein", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-700/70 px-4 py-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold tracking-wide text-fg">
              {Icon && <Icon size={15} className="text-brand" />}
              {title}
            </h2>
            {subtitle && <p className="mt-0.5 text-xs text-fg-faint">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cx(pad && "p-4")}>{children}</div>
    </section>
  );
}

const TONES: Record<string, string> = {
  ok: "bg-ok/10 text-ok ring-ok/25",
  warn: "bg-warn/10 text-warn ring-warn/25",
  high: "bg-high/10 text-high ring-high/30",
  crit: "bg-crit/12 text-crit ring-crit/30",
  info: "bg-info/10 text-info ring-info/25",
  brand: "bg-brand/10 text-brand ring-brand/25",
  violet: "bg-violet/10 text-violet ring-violet/25",
  muted: "bg-ink-700/60 text-fg-muted ring-ink-600",
};
export type Tone = keyof typeof TONES;

export function Badge({ tone = "muted", children, dot, className }: { tone?: Tone; children: ReactNode; dot?: boolean; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider ring-1 ring-inset", TONES[tone], className)}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export const severityTone = (s?: string | null): Tone =>
  s === "CRITICAL" ? "crit" : s === "HIGH" ? "high" : s === "MEDIUM" ? "warn" : s === "LOW" ? "info" : "muted";

export const stateTone = (s?: string | null): Tone =>
  ({ OPEN: "crit", ACKNOWLEDGED: "warn", RESOLVED: "ok", CLOSED: "muted", PENDING: "warn", ACCEPTED: "ok", REJECTED: "muted",
     REVISION_REQUESTED: "violet", SUPERSEDED: "muted", COMPLETED: "brand", ACTIVE: "ok", CANDIDATE: "warn", RETIRED: "muted",
     REJECTED_QC: "crit", DECLINED: "muted", VERIFIED: "ok", REPORTED: "warn", RUNNING: "info", ESCALATED: "high",
     FAILED: "crit", HIGH: "ok", MEDIUM: "warn", LOW: "crit" } as Record<string, Tone>)[s ?? ""] ?? "muted";

export const SeverityBadge = ({ s }: { s?: string | null }) => <Badge tone={severityTone(s)} dot>{s ?? "—"}</Badge>;
export const StateBadge = ({ s }: { s?: string | null }) => <Badge tone={stateTone(s)}>{(s ?? "—").replace(/_/g, " ")}</Badge>;

export function Stat({ label, value, unit, hint, tone, icon: Icon }: {
  label: string; value: ReactNode; unit?: string; hint?: ReactNode; tone?: Tone; icon?: LucideIcon;
}) {
  const color = tone ? TONES[tone].split(" ").find((c) => c.startsWith("text-")) : "text-fg";
  return (
    <div className="relative min-w-0 overflow-hidden rounded-xl border border-ink-700/80 bg-gradient-to-b from-ink-800/90 to-ink-850/90 p-4 shadow-panel animate-fadein">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium uppercase tracking-[0.12em] text-fg-faint">{label}</span>
        {Icon && <Icon size={15} className="text-fg-faint" />}
      </div>
      <div className={cx("mt-2 flex items-baseline gap-1.5 font-mono text-2xl font-semibold tabular-nums", color)}>
        {value}
        {unit && <span className="text-xs font-normal text-fg-muted">{unit}</span>}
      </div>
      {hint && <div className="mt-1 text-xs text-fg-muted">{hint}</div>}
    </div>
  );
}

export function Button({ children, onClick, variant = "default", disabled, icon: Icon, busy, type = "button", size = "md", title }: {
  children?: ReactNode; onClick?: () => void; variant?: "default" | "primary" | "danger" | "ghost"; disabled?: boolean;
  icon?: LucideIcon; busy?: boolean; type?: "button" | "submit"; size?: "sm" | "md"; title?: string;
}) {
  const v = {
    default: "bg-ink-750 text-fg ring-1 ring-inset ring-ink-600 hover:bg-ink-700 hover:ring-ink-500",
    primary: "bg-brand text-ink-950 hover:bg-brand-dim shadow-[0_0_0_1px_rgba(45,212,191,0.4),0_6px_20px_-8px_rgba(45,212,191,0.6)]",
    danger: "bg-crit/15 text-crit ring-1 ring-inset ring-crit/40 hover:bg-crit/25",
    ghost: "text-fg-muted hover:bg-ink-750 hover:text-fg",
  }[variant];
  return (
    <button type={type} title={title} onClick={onClick} disabled={disabled || busy}
      className={cx("inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-40",
        size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-2 text-sm", v)}>
      {busy ? <Loader2 size={14} className="animate-spin" /> : Icon && <Icon size={14} />}
      {children}
    </button>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-fg-faint">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-fg-faint">{hint}</span>}
    </label>
  );
}

const inputCls = "w-full rounded-lg border border-ink-600 bg-ink-900/80 px-3 py-2 text-sm text-fg placeholder:text-fg-faint outline-none transition focus:border-brand/70 focus:ring-2 focus:ring-brand/20";
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(inputCls, p.className)} />;
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea rows={3} {...p} className={cx(inputCls, "resize-y", p.className)} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(inputCls, "pr-8", p.className)} />;

export function Table({ head, children, dense, empty }: { head: ReactNode[]; children: ReactNode; dense?: boolean; empty?: ReactNode }) {
  const hasRows = Array.isArray(children) ? children.length > 0 : !!children;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-ink-700 text-[11px] uppercase tracking-wider text-fg-faint">
            {head.map((h, i) => <th key={i} className={cx("whitespace-nowrap px-3 font-medium", dense ? "py-2" : "py-2.5")}>{h}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-ink-700/60">{children}</tbody>
      </table>
      {!hasRows && <div className="py-8 text-center text-sm text-fg-faint">{empty ?? "No records"}</div>}
    </div>
  );
}

export const Td = ({ children, className, mono }: { children?: ReactNode; className?: string; mono?: boolean }) => (
  <td className={cx("whitespace-nowrap px-3 py-2.5", mono && "font-mono text-[12.5px] tabular-nums", className)}>{children}</td>
);

export function Empty({ icon: Icon, title, children }: { icon?: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      {Icon && <div className="rounded-full bg-ink-750 p-3 text-fg-faint"><Icon size={20} /></div>}
      <div className="text-sm font-medium text-fg-muted">{title}</div>
      {children && <div className="max-w-md text-xs text-fg-faint">{children}</div>}
    </div>
  );
}

export const Spinner = () => (
  <div className="flex items-center justify-center py-16 text-fg-faint"><Loader2 className="animate-spin" size={22} /></div>
);

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-crit/30 bg-crit/10 px-3 py-2 text-sm text-crit">{error}</div>;
}

export function KV({ items, cols = 2 }: { items: [ReactNode, ReactNode][]; cols?: number }) {
  return (
    <dl className={cx("grid gap-x-6 gap-y-3", cols === 3 ? "sm:grid-cols-3" : cols === 4 ? "sm:grid-cols-4" : "sm:grid-cols-2")}>
      {items.map(([k, v], i) => (
        <div key={i} className="min-w-0">
          <dt className="text-[11px] uppercase tracking-wider text-fg-faint">{k}</dt>
          <dd className="mt-0.5 truncate font-mono text-[13px] text-fg">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function JsonView({ value }: { value: unknown }) {
  const [open, setOpen] = useState(false);
  if (value === null || value === undefined) return null;
  return (
    <div>
      <button onClick={() => setOpen(!open)} className="text-[11px] font-medium text-brand hover:underline">
        {open ? "Hide raw data" : "Show raw data"}
      </button>
      {open && (
        <pre className="mt-2 max-h-80 overflow-auto rounded-lg border border-ink-700 bg-ink-950/70 p-3 font-mono text-[11px] leading-relaxed text-fg-muted">
          {JSON.stringify(value, null, 2)}
        </pre>
      )}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-lg border border-ink-700 bg-ink-900/70 p-0.5">
      {items.map((it) => (
        <button key={it.id} onClick={() => onChange(it.id)}
          className={cx("rounded-md px-3 py-1.5 text-xs font-medium transition-all",
            value === it.id ? "bg-ink-700 text-fg shadow-sm" : "text-fg-muted hover:text-fg")}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, kicker }: { title: string; subtitle?: ReactNode; actions?: ReactNode; kicker?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-end md:justify-between animate-fadein">
      <div>
        {kicker && <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-brand/80">{kicker}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-fg">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-fg-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="flex items-center gap-2">
      {steps.map((s, i) => (
        <li key={s} className="flex items-center gap-2">
          <span className={cx("flex h-6 items-center rounded-full px-2.5 text-[11px] font-semibold uppercase tracking-wider ring-1 ring-inset transition-all",
            i < current ? "bg-brand/10 text-brand ring-brand/30" : i === current ? "bg-brand text-ink-950 ring-brand" : "text-fg-faint ring-ink-600")}>
            {s}
          </span>
          {i < steps.length - 1 && <span className={cx("h-px w-6", i < current ? "bg-brand/50" : "bg-ink-600")} />}
        </li>
      ))}
    </ol>
  );
}
