import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, cx, fmtDate, pct } from "../components/ui";
import type { TraceDetail, TraceStep } from "../types";

const LABEL: Record<string, string> = {
  query_understanding: "Query understanding", planning: "Planning", retrieval: "Retrieval", relevance_evaluation: "Relevance check",
  answer_generation: "Answer generation", hallucination_verification: "Verification", fallback: "Fallback", response: "Response",
};

function Waterfall({ steps }: { steps: TraceStep[] }) {
  const agent = steps.filter((s) => !s.node.startsWith("tool:"));
  const total = Math.max(agent.reduce((a, s) => a + s.duration_ms, 0), 1);
  let offset = 0;
  return (
    <ol className="space-y-1" aria-label="Execution timeline">
      {agent.map((s, i) => {
        const left = (offset / total) * 100; offset += s.duration_ms;
        const width = Math.max((s.duration_ms / total) * 100, 1.5);
        const tone = s.status === "error" ? "bg-danger" : s.event === "fallback" ? "bg-danger/70" : s.event === "retry" ? "bg-amber" : "bg-emerald";
        return (
          <li key={i}>
            <details className="group rounded-md hover:bg-raised/60">
              <summary className="grid cursor-pointer list-none grid-cols-[9.5rem_1fr_4.5rem] items-center gap-3 px-2 py-1.5 text-sm">
                <span className="truncate">{LABEL[s.node] ?? s.node}{s.event && <span className={cx("ml-1.5 text-xs", s.event === "retry" ? "text-amber" : "text-danger")}>{s.event}</span>}</span>
                <span className="relative h-2 rounded-full bg-raised"><span className={cx("absolute top-0 h-2 rounded-full", tone)} style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }} /></span>
                <span className="text-right font-mono text-xs text-muted">{s.duration_ms} ms</span>
              </summary>
              <pre className="mx-2 mb-2 overflow-x-auto rounded-md border border-line bg-ink p-3 font-mono text-xs text-muted">{JSON.stringify({ status: s.status, ...s.details }, null, 2)}</pre>
            </details>
          </li>);
      })}
    </ol>
  );
}

function Detail({ t }: { t: TraceDetail }) {
  const tools = t.steps.filter((s) => s.node.startsWith("tool:"));
  const attempts = t.steps.filter((s) => s.node === "retrieval");
  return (
    <div className="space-y-4">
      <Card>
        <p className="text-sm">{t.query}</p>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted">
          <Badge>{t.status}</Badge><span>{t.duration_ms} ms total</span><span>groundedness {pct(t.groundedness)}</span>
          <span>relevance {pct(t.retrieval_confidence)}</span><span>{t.retry_count} retr{t.retry_count === 1 ? "y" : "ies"}</span>
          {t.fallback_used && <span className="text-danger">fallback used</span>}<span className="text-faint">{fmtDate(t.created_at)}</span></div>
      </Card>
      <Card title="Execution timeline"><Waterfall steps={t.steps} /></Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title={`Retrieval attempts (${attempts.length})`}>{attempts.length === 0 ? <Empty>None.</Empty> : <ul className="space-y-2 text-sm">{attempts.map((a, i) => (
          <li key={i}><span className="text-muted">Attempt {String(a.details.attempt)}: </span>{String(a.details.strategy)}, {String(a.details.hits)} passages</li>))}</ul>}</Card>
        <Card title={`Tool calls (${tools.length})`}>{tools.length === 0 ? <Empty>None.</Empty> : <ul className="space-y-2 text-sm">{tools.map((a, i) => (
          <li key={i} className="flex justify-between"><span className="font-mono text-xs">{a.node.slice(5)}</span><span className="text-muted">{a.status} · {a.duration_ms} ms</span></li>))}</ul>}</Card>
      </div>
    </div>
  );
}

export default function Monitor() {
  const [params, setParams] = useSearchParams();
  const list = useAsync(() => api.traces(), []);
  const selected = params.get("trace") ?? list.data?.[0]?.id ?? null;
  const detail = useAsync(() => (selected ? api.trace(selected) : Promise.resolve(null)), [selected]);
  useEffect(() => { document.title = "Agent monitor"; }, []);

  return (
    <div className="mx-auto max-w-6xl p-6 md:p-8">
      <PageHeader title="Agent monitor" subtitle="Every question runs through a graph of agents. Open a run to see each stage, retries, tool calls and fallbacks." />
      {list.error ? <ErrorNote message={list.error} onRetry={list.reload} /> : list.loading && !list.data ? <Spinner label="Loading" /> :
        !list.data?.length ? <Empty>No runs yet. Ask a question to create a trace.</Empty> : (
        <div className="grid gap-5 lg:grid-cols-[18rem_1fr]">
          <ul className="max-h-[70vh] space-y-1 overflow-y-auto" aria-label="Runs">
            {list.data.map((r) => (
              <li key={r.id}><button onClick={() => setParams({ trace: r.id })} className={cx("w-full rounded-md border px-3 py-2 text-left",
                r.id === selected ? "border-emerald/50 bg-raised" : "border-transparent hover:bg-raised")}>
                <div className="truncate text-sm">{r.query}</div>
                <div className="mt-1 flex items-center gap-2 text-xs text-faint"><Badge>{r.status}</Badge><span>{r.duration_ms} ms</span></div></button></li>))}
          </ul>
          <div className="min-w-0">{detail.error ? <ErrorNote message={detail.error} /> : detail.loading ? <Spinner label="Loading trace" /> : detail.data ? <Detail t={detail.data} /> : null}</div>
        </div>)}
    </div>
  );
}
