import { useState } from "react";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, cx } from "../components/ui";
import type { Comparison, Requirement, Summary } from "../types";

type Tab = "summary" | "requirements" | "compare";
const TYPE_TITLE: Record<Requirement["type"], string> = { obligation: "Obligations", prohibition: "Prohibitions", deadline: "Deadlines" };

export default function Analysis() {
  const docs = useAsync(() => api.documents({ status: "ready" }), []);
  const [tab, setTab] = useState<Tab>("summary");
  const [docId, setDocId] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [reqs, setReqs] = useState<Requirement[] | null>(null);
  const [cmp, setCmp] = useState<Comparison | null>(null);
  const list = docs.data ?? [];
  const selected = docId || list[0]?.id || "";

  async function run(fn: () => Promise<void>) { setBusy(true); setError(null); try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } }
  const togglePick = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < 5 ? [...p, id] : p));
  const nameOf = (id: string) => list.find((d) => d.id === id)?.filename ?? id;

  return (
    <div className="mx-auto max-w-4xl p-6 md:p-8">
      <PageHeader title="Analysis" subtitle="Summaries, extracted requirements and cross-document comparisons. Every extracted requirement is a sentence from the document, with its page." />
      <div role="tablist" className="mb-5 flex gap-1 border-b border-line">
        {(["summary", "requirements", "compare"] as Tab[]).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => { setTab(t); setError(null); }}
            className={cx("-mb-px border-b-2 px-3 py-2 text-sm capitalize", tab === t ? "border-emerald text-text" : "border-transparent text-muted hover:text-text")}>{t}</button>))}
      </div>
      {docs.error && <ErrorNote message={docs.error} onRetry={docs.reload} />}
      {!docs.loading && list.length === 0 && !docs.error && <Empty>No ready documents. Upload one in Documents first.</Empty>}
      {list.length > 0 && (
        <>
          {tab !== "compare" ? (
            <div className="flex flex-wrap gap-2">
              <select className="input !w-auto min-w-[14rem]" aria-label="Document" value={selected} onChange={(e) => { setDocId(e.target.value); setSummary(null); setReqs(null); }}>
                {list.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}</select>
              <button className="btn-primary" disabled={busy} onClick={() => void run(async () => {
                if (tab === "summary") setSummary(await api.summarize(selected)); else setReqs((await api.requirements(selected)).items); })}>
                {tab === "summary" ? "Summarise" : "Extract requirements"}</button>
            </div>) : (
            <div>
              <p className="mb-2 text-sm text-muted">Choose two to five documents.</p>
              <div className="flex flex-wrap gap-2">{list.map((d) => <button key={d.id} aria-pressed={picked.includes(d.id)} onClick={() => togglePick(d.id)}
                className={cx("rounded-full border px-3 py-1 text-sm", picked.includes(d.id) ? "border-emerald bg-emerald-dim text-emerald-soft" : "border-line text-muted hover:text-text")}>{d.filename}</button>)}</div>
              <button className="btn-primary mt-3" disabled={busy || picked.length < 2} onClick={() => void run(async () => setCmp(await api.compare(picked)))}>Compare</button>
            </div>)}
          {busy && <div className="mt-5"><Spinner label="Analysing" /></div>}
          {error && <div className="mt-5"><ErrorNote message={error} /></div>}

          {tab === "summary" && summary && !busy && (
            <Card className="mt-5" title="Summary" action={<span className="text-xs text-faint">pages {summary.pages_covered.join(", ")}</span>}>
              <p className="leading-relaxed">{summary.summary}</p>
              {summary.sampled && <p className="mt-3 rounded-md bg-amber-dim px-3 py-2 text-xs text-amber">This document is long, so an evenly spaced sample of its passages was summarised, not every passage.</p>}
              {summary.key_points.length > 0 && <ul className="mt-4 list-disc space-y-1.5 pl-5 text-sm text-muted">{summary.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul>}
            </Card>)}

          {tab === "requirements" && reqs && !busy && (reqs.length === 0 ? <Empty>No obligations, prohibitions or deadlines were found.</Empty> : (
            <div className="mt-5 space-y-4">{(Object.keys(TYPE_TITLE) as Requirement["type"][]).map((t) => {
              const items = reqs.filter((r) => r.type === t); if (!items.length) return null;
              return <Card key={t} title={`${TYPE_TITLE[t]} (${items.length})`}><ul className="divide-y divide-line">{items.map((r, i) => (
                <li key={i} className="py-2.5 text-sm"><p>{r.text}</p><p className="mt-1 text-xs text-faint">Page {r.page}{r.section ? ` · ${r.section}` : ""}
                  {r.deadline && <> · <Badge tone="processing">{r.deadline}</Badge></>}</p></li>))}</ul></Card>; })}</div>))}

          {tab === "compare" && cmp && !busy && (
            <div className="mt-5 grid gap-4 md:grid-cols-2">
              <Card title="In common" className="md:col-span-2">{cmp.similarities.length ? <ul className="flex flex-wrap gap-1.5">{cmp.similarities.map((s, i) => <li key={i} className="rounded-md bg-raised px-2 py-1 text-sm">{s}</li>)}</ul> : <p className="text-sm text-muted">Nothing in common was reported.</p>}</Card>
              {Object.entries(cmp.differences).map(([name, items]) => (
                <Card key={name} title={`Only in ${name}`}><ul className="space-y-1.5 text-sm text-muted">{items.map((s, i) => <li key={i}>{s}</li>)}</ul></Card>))}
              {cmp.sampled && <p className="text-xs text-amber md:col-span-2">At least one document was sampled rather than read in full.</p>}
              <p className="text-xs text-faint md:col-span-2">Compared: {cmp.documents.map((d) => nameOf(d.id) || d.name).join(", ")}</p>
            </div>)}
        </>)}
    </div>
  );
}
