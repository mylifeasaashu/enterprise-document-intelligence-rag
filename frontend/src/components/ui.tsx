import type { ReactNode } from "react";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Card({ title, action, children, className }: { title?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-lg border border-line bg-panel", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-sm font-medium text-text">{title}</h2>{action}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex items-end justify-between gap-4">
      <div><h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 max-w-xl text-sm text-muted">{subtitle}</p>}</div>
      {action}
    </div>
  );
}

const TONES: Record<string, string> = {
  ready: "bg-emerald-dim text-emerald-soft", answered: "bg-emerald-dim text-emerald-soft", ok: "bg-emerald-dim text-emerald-soft",
  processing: "bg-amber-dim text-amber", no_answer: "bg-amber-dim text-amber", fallback: "bg-amber-dim text-amber",
  failed: "bg-danger-dim text-danger", error: "bg-danger-dim text-danger",
};
export function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  const key = tone ?? String(children);
  return <span className={cx("inline-block rounded-full px-2 py-0.5 text-xs font-medium", TONES[key] ?? "bg-raised text-muted")}>
    {String(children).replace("_", " ")}</span>;
}

export function Spinner({ label }: { label?: string }) {
  return <span className="inline-flex items-center gap-2 text-sm text-muted" role="status">
    <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-line-strong border-t-emerald motion-reduce:animate-none" />{label}</span>;
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div role="alert" className="flex items-center justify-between gap-3 rounded-md border border-danger/30 bg-danger-dim/60 px-3 py-2 text-sm text-danger">
    <span>{message}</span>{onRetry && <button className="underline" onClick={onRetry}>Retry</button>}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-10 text-center text-sm text-muted">{children}</p>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return <div><div className="text-sm text-muted">{label}</div>
    <div className="mt-1 text-2xl font-semibold tabular-nums">{value}</div>{hint && <div className="mt-0.5 text-xs text-faint">{hint}</div>}</div>;
}

export const fmtBytes = (n: number) => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`;
export const fmtDate = (s: string) => new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const pct = (v: number | null | undefined) => (v == null ? "n/a" : `${Math.round(v * 100)}%`);
