import { useMemo, useState } from "react";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, cx, fmtDate } from "../components/ui";
import type { EvalCase, EvalRun } from "../types";

const METRICS: [string, string, string][] = [
  ["precision_at_5", "Precision@5", "Share of the top 5 passages that are relevant. Capped by how many relevant passages exist."],
  ["recall_at_5", "Recall@5", "Share of all relevant passages found in the top 5."],
  ["mrr", "MRR", "Average of 1 / rank of the first relevant passage."],
  ["hit_rate_at_5", "Hit rate@5", "Questions with at least one relevant passage in the top 5."],
  ["answer_correctness", "Answer correctness", "Answers containing every expected fact."],
  ["citation_accuracy", "Citation accuracy", "Citations pointing at a passage that holds the evidence."],
  ["faithfulness", "Faithfulness", "Claims judged supported (by the system's own verifier)."],
  ["unanswerable_handling", "Unanswerable handling", "Unanswerable questions correctly declined, with no citations."],
];

function Trend({ runs, metric }: { runs: EvalRun[]; metric: string }) {
  const pts = runs.map((r) => r.metrics[metric]).map((v) => (typeof v === "number" ? v : null));
  const W = 560, H = 140, P = 24;
  const x = (i: number) => (pts.length === 1 ? W / 2 : P + (i * (W - 2 * P)) / (pts.length - 1));
  const y = (v: number) => H - P - v * (H - 2 * P);
  const path = pts.map((v, i) => (v == null ? "" : `${i === 0 || pts[i - 1] == null ? "M" : "L"}${x(i)},${y(v)}`)).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${metric} over ${runs.length} runs`}>
      {[0, 0.5, 1].map((g) => <g key={g}><line x1={P} x2={W - P} y1={y(g)} y2={y(g)} stroke="#252a27" /><text x={2} y={y(g) + 4} fontSize="10" fill="#5f6762">{g * 100}%</text></g>)}
      <path d={path} fill="none" stroke="#3d9a77" strokeWidth="2" />
      {pts.map((v, i) => v != null && <circle key={i} cx={x(i)} cy={y(v)} r="3.5" fill="#58b08f"><title>{`${fmtDate(runs[i].created_at)}: ${Math.round(v * 100)}%`}</title></circle>)}
    </svg>
  );
}

export default function Evaluation() {
  const runs = useAsync(() => api.evaluations(), []);
  const [metric, setMetric] = useState("hit_rate_at_5");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cases, setCases] = useState<EvalCase[] | null>(null);
  const list = runs.data ?? [];
  const latest = list[list.length - 1];
  const mock = useMemo(() => latest?.run_name.startsWith("mock"), [latest]);

  async function run() {
    setRunning(true); setError(null);
    try { const r = await api.runEvaluation(); setCases(r.cases); runs.reload(); } catch (e) { setError((e as Error).message); } finally { setRunning(false); }
  }

  return (
    <div className="mx-auto max-w-5xl p-6 md:p-8">
      <PageHeader title="Evaluation" subtitle="Runs a fixed question set against the bundled sample documents in an isolated index, so results are reproducible and never touch your uploads."
        action={<button className="btn-primary" disabled={running} onClick={() => void run()}>{running ? "Running" : "Run evaluation"}</button>} />
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      {runs.error && <ErrorNote message={runs.error} onRetry={runs.reload} />}
      {running && <div className="mb-4"><Spinner label="Running the question set" /></div>}
      {!runs.loading && !latest ? <Empty>No evaluation runs yet. Run one to see metrics.</Empty> : latest && (<>
        {mock && <p className="mb-4 rounded-md bg-amber-dim px-3 py-2 text-sm text-amber">The latest run used the mock LLM and hash embeddings on a small corpus with questions that reuse the documents&apos; wording. Treat these numbers as a check that the pipeline works, not as a measure of answer quality.</p>}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {METRICS.map(([k, label, help]) => { const v = latest.metrics[k]; return (
            <button key={k} onClick={() => setMetric(k)} title={help} aria-pressed={metric === k}
              className={cx("rounded-lg border p-4 text-left", metric === k ? "border-emerald/60 bg-panel" : "border-line bg-panel hover:border-line-strong")}>
              <div className="text-sm text-muted">{label}</div>
              <div className="mt-1 text-2xl font-semibold tabular-nums">{typeof v === "number" ? v.toFixed(2) : "n/a"}</div></button>); })}
        </div>
        <Card className="mt-4" title={`${METRICS.find((m) => m[0] === metric)?.[1]} over time`} action={<span className="text-xs text-faint">{list.length} run{list.length === 1 ? "" : "s"} · {latest.num_cases} questions each</span>}>
          <p className="mb-2 text-sm text-muted">{METRICS.find((m) => m[0] === metric)?.[2]}</p><Trend runs={list} metric={metric} />
        </Card>
        {cases && (
          <Card className="mt-4" title="Latest run by question"><div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead className="text-muted"><tr className="border-b border-line"><th className="pb-2 pr-3 font-normal">Question</th><th className="pb-2 pr-3 font-normal">Outcome</th><th className="pb-2 font-normal">Result</th></tr></thead>
            <tbody className="divide-y divide-line">{cases.map((c) => { const ok = c.answerable ? c.correct : c.declined; return (
              <tr key={c.id}><td className="py-2.5 pr-3">{c.question}{!c.answerable && <span className="ml-2 text-xs text-faint">(unanswerable)</span>}</td>
                <td className="py-2.5 pr-3"><Badge>{c.status}</Badge></td><td className="py-2.5"><Badge tone={ok ? "ok" : "failed"}>{ok ? "pass" : "fail"}</Badge></td></tr>); })}</tbody></table></div></Card>)}
      </>)}
    </div>
  );
}
