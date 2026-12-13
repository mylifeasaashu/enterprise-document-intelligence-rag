import { Link } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, Stat, fmtDate, pct } from "../components/ui";

const STATUS_ORDER = ["answered", "no_answer", "fallback", "error"];
const BAR: Record<string, string> = { answered: "bg-emerald", no_answer: "bg-amber", fallback: "bg-amber/60", error: "bg-danger" };

export default function Dashboard() {
  const { data: s, error, loading, reload } = useAsync(() => api.stats(), []);
  if (loading && !s) return <div className="p-8"><Spinner label="Loading" /></div>;
  if (error || !s) return <div className="p-8"><ErrorNote message={error ?? "No data"} onRetry={reload} /></div>;
  const total = s.queries_total;
  return (
    <div className="mx-auto max-w-5xl p-6 md:p-8">
      <PageHeader title="Dashboard" subtitle="Live figures from your workspace: documents, queries, and how well answers were supported." />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card><Stat label="Documents" value={s.documents_total} hint={`${s.documents_ready} ready${s.documents_failed ? `, ${s.documents_failed} failed` : ""}`} /></Card>
        <Card><Stat label="Queries" value={total} hint={s.avg_duration_ms != null ? `${Math.round(s.avg_duration_ms)} ms average` : "none yet"} /></Card>
        <Card><Stat label="Groundedness" value={pct(s.avg_groundedness)} hint="claims supported by cited text" /></Card>
        <Card><Stat label="Retrieval confidence" value={pct(s.avg_retrieval_confidence)} hint="query terms found in passages" /></Card>
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-5">
        <Card title="Outcomes" className="lg:col-span-2">
          {total === 0 ? <Empty>No questions asked yet.</Empty> : (<>
            <div className="flex h-2.5 overflow-hidden rounded-full bg-raised" role="img"
              aria-label={STATUS_ORDER.map((k) => `${k}: ${s.queries_by_status[k] ?? 0}`).join(", ")}>
              {STATUS_ORDER.map((k) => (s.queries_by_status[k] ? <div key={k} className={BAR[k]} style={{ width: `${(s.queries_by_status[k] / total) * 100}%` }} /> : null))}
            </div>
            <ul className="mt-4 space-y-1.5 text-sm">
              {STATUS_ORDER.filter((k) => s.queries_by_status[k]).map((k) => (
                <li key={k} className="flex justify-between"><Badge>{k}</Badge><span className="tabular-nums text-muted">{s.queries_by_status[k]}</span></li>))}
            </ul></>)}
        </Card>
        <Card title="Recent activity" className="lg:col-span-3">
          {s.recent.length === 0 ? <Empty>Activity appears here after your first question.</Empty> : (
            <ul className="divide-y divide-line">
              {s.recent.map((r) => (
                <li key={r.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div className="min-w-0"><Link to={`/monitor?trace=${r.id}`} className="block truncate hover:text-emerald-soft">{r.query}</Link>
                    <span className="text-xs text-faint">{fmtDate(r.created_at)} · {r.duration_ms} ms</span></div>
                  <Badge>{r.status}</Badge></li>))}
            </ul>)}
        </Card>
      </div>
    </div>
  );
}
