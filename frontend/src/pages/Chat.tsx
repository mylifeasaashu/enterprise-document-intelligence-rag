import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import { useAsync } from "../hooks/useAsync";
import { Badge, ErrorNote, Spinner, cx, pct } from "../components/ui";
import type { Candidate, ChatResult, Citation, TraceStep } from "../types";

interface Msg { id: string; role: "user" | "assistant"; content: string; citations: Citation[]; result?: ChatResult; stages?: TraceStep[]; pending?: boolean; error?: string }

const STAGE_LABEL: Record<string, string> = {
  query_understanding: "Understanding the question", planning: "Planning", retrieval: "Retrieving passages",
  relevance_evaluation: "Checking relevance", answer_generation: "Drafting an answer", hallucination_verification: "Verifying each claim",
  fallback: "Falling back", response: "Finalising",
};

function StageRail({ stages }: { stages: TraceStep[] }) {
  return (
    <ol className="space-y-1 text-sm" aria-live="polite" aria-label="Agent progress">
      {stages.map((s, i) => (
        <li key={i} className="step-in flex items-center gap-2 text-muted">
          <span className={cx("h-1.5 w-1.5 rounded-full", s.event === "retry" ? "bg-amber" : s.event === "fallback" || s.status === "error" ? "bg-danger" : "bg-emerald")} />
          <span>{STAGE_LABEL[s.node] ?? s.node}{s.event ? ` (${s.event})` : ""}</span>
          <span className="font-mono text-xs text-faint">{s.duration_ms} ms</span>
        </li>))}
    </ol>
  );
}

function Answer({ text, citations, onOpen }: { text: string; citations: Citation[]; onOpen: (c: Citation) => void }) {
  return <p className="whitespace-pre-wrap leading-relaxed">{text.split(/(\[\d+\])/).map((part, i) => {
    const m = /^\[(\d+)\]$/.exec(part);
    const c = m && citations.find((x) => x.index === Number(m[1]));
    return c ? <button key={i} onClick={() => onOpen(c)} title={`${c.document_name}, page ${c.page}`}
      className="mx-0.5 rounded bg-emerald-dim px-1.5 text-xs font-medium text-emerald-soft hover:bg-emerald hover:text-ink">{part}</button> : <Fragment key={i}>{part}</Fragment>;
  })}</p>;
}

function Candidates({ items }: { items: Candidate[] }) {
  if (!items.length) return null;
  return (
    <details className="mt-3 text-sm text-muted">
      <summary className="cursor-pointer">Closest passages found (not verified as an answer)</summary>
      <ul className="mt-2 space-y-2">{items.map((c, i) => <li key={i} className="rounded-md border border-line px-3 py-2">
        <div className="text-xs text-faint">{c.document_name}, page {c.page}</div><div className="mt-0.5">{c.excerpt}</div></li>)}</ul>
    </details>
  );
}

export default function Chat() {
  const convs = useAsync(() => api.conversations(), []);
  const docs = useAsync(() => api.documents({ status: "ready" }), []);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [scope, setScope] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [source, setSource] = useState<Citation | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [msgs]);

  async function open(id: string) {
    setLoadError(null); setSource(null);
    try {
      const c = await api.conversation(id);
      setActiveId(id); setMsgs(c.messages.map((m) => ({ id: m.id, role: m.role, content: m.content, citations: m.citations ?? [] })));
    } catch (e) { setLoadError((e as Error).message); }
  }
  const fresh = () => { setActiveId(null); setMsgs([]); setSource(null); setLoadError(null); };

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const text = input.trim(); if (!text || sending) return;
    const uid = `u${Date.now()}`, aid = `a${Date.now()}`;
    setInput(""); setSending(true); setSource(null);
    setMsgs((m) => [...m, { id: uid, role: "user", content: text, citations: [] }, { id: aid, role: "assistant", content: "", citations: [], stages: [], pending: true }]);
    const patch = (p: Partial<Msg>) => setMsgs((m) => m.map((x) => (x.id === aid ? { ...x, ...p } : x)));
    try {
      const r = await api.chatStream({ message: text, conversation_id: activeId, document_ids: scope.length ? scope : null },
        (s) => setMsgs((m) => m.map((x) => (x.id === aid ? { ...x, stages: [...(x.stages ?? []), s] } : x))));
      patch({ content: r.answer, citations: r.citations, result: r, pending: false });
      if (!activeId) setActiveId(r.conversation_id);
      convs.reload();
    } catch (err) { patch({ pending: false, error: (err as Error).message }); } finally { setSending(false); }
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } };
  const toggle = (id: string) => setScope((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <div className="relative flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-line lg:flex">
        <div className="p-3"><button className="btn-ghost w-full" onClick={fresh}>New conversation</button></div>
        <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
          {convs.data?.map((c) => <li key={c.id}><button onClick={() => void open(c.id)} className={cx("w-full truncate rounded-md px-2.5 py-1.5 text-left text-sm",
            c.id === activeId ? "bg-raised text-text" : "text-muted hover:bg-raised")}>{c.title}</button></li>)}
          {convs.data?.length === 0 && <li className="px-2.5 text-xs text-faint">No conversations yet.</li>}
        </ul>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 md:px-8">
          <div className="mx-auto max-w-3xl space-y-6">
            {loadError && <ErrorNote message={loadError} />}
            {msgs.length === 0 && !loadError && (
              <div className="pt-16 text-center"><h1 className="text-lg font-semibold">Ask your documents</h1>
                <p className="mx-auto mt-2 max-w-md text-sm text-muted">Answers cite the document and page they come from. If the documents don&apos;t support an answer, you&apos;ll be told so.</p>
                {docs.data?.length === 0 && <p className="mt-4 text-sm text-amber">No documents are ready yet. <Link to="/documents" className="underline">Upload one first.</Link></p>}</div>)}
            {msgs.map((m) => m.role === "user" ? (
              <div key={m.id} className="flex justify-end"><div className="max-w-[85%] rounded-lg bg-raised px-4 py-2.5 text-sm">{m.content}</div></div>
            ) : (
              <div key={m.id} className="max-w-[92%] text-sm">
                {m.pending && <div><div className="mb-2"><Spinner label="Working" /></div><StageRail stages={m.stages ?? []} /></div>}
                {m.error && <ErrorNote message={m.error} />}
                {!m.pending && !m.error && (<>
                  <Answer text={m.content} citations={m.citations} onOpen={setSource} />
                  {m.citations.length > 0 && <ul className="mt-3 flex flex-wrap gap-2">{m.citations.map((c) => (
                    <li key={c.chunk_id}><button onClick={() => setSource(c)} className="rounded-md border border-line px-2 py-1 text-xs text-muted hover:border-emerald hover:text-text">
                      [{c.index}] {c.document_name}, p.{c.page}</button></li>))}</ul>}
                  {m.result && (<div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-faint">
                    <Badge>{m.result.status}</Badge><span>relevance {pct(m.result.retrieval_confidence)}</span>
                    {m.result.groundedness != null && <span>groundedness {pct(m.result.groundedness)}</span>}
                    {m.result.retrieval_attempts > 1 && <span>{m.result.retrieval_attempts - 1} retrieval retr{m.result.retrieval_attempts === 2 ? "y" : "ies"}</span>}
                    {m.result.regenerations > 0 && <span>regenerated {m.result.regenerations}×</span>}
                    <Link to={`/monitor?trace=${m.result.trace_id}`} className="underline hover:text-text">View trace</Link></div>)}
                  {m.result && m.result.status !== "answered" && <Candidates items={m.result.unverified_candidates} />}
                </>)}
              </div>))}
            <div ref={bottom} />
          </div>
        </div>

        <form onSubmit={send} className="border-t border-line bg-ink px-4 py-3 md:px-8">
          <div className="mx-auto max-w-3xl">
            {docs.data && docs.data.length > 1 && (
              <div className="mb-2 flex flex-wrap items-center gap-1.5 text-xs"><span className="text-faint">Search in:</span>
                {docs.data.map((d) => <button type="button" key={d.id} aria-pressed={scope.includes(d.id)} onClick={() => toggle(d.id)}
                  className={cx("max-w-[11rem] truncate rounded-full border px-2.5 py-0.5", scope.includes(d.id) ? "border-emerald bg-emerald-dim text-emerald-soft" : "border-line text-muted hover:text-text")}>{d.filename}</button>)}
                {scope.length === 0 && <span className="text-faint">all documents</span>}</div>)}
            <div className="flex gap-2">
              <textarea className="input resize-none" rows={2} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={onKey} maxLength={4000}
                placeholder="Ask a question about your documents" aria-label="Question" />
              <button className="btn-primary self-end" disabled={sending || !input.trim()}>Ask</button>
            </div>
          </div>
        </form>
      </div>

      {source && (
        <aside className="panel-in absolute inset-y-0 right-0 z-10 w-full max-w-sm overflow-y-auto border-l border-line bg-panel p-5 shadow-xl md:static md:z-auto md:w-80 md:shadow-none" aria-label="Source">
          <div className="flex items-start justify-between gap-2"><h2 className="text-sm font-medium">Source [{source.index}]</h2>
            <button className="text-sm text-muted hover:text-text" onClick={() => setSource(null)} aria-label="Close source">Close</button></div>
          <dl className="mt-4 space-y-3 text-sm">
            <div><dt className="text-xs text-faint">Document</dt><dd>{source.document_name}</dd></div>
            <div><dt className="text-xs text-faint">Page</dt><dd>{source.page}</dd></div>
            {source.section && <div><dt className="text-xs text-faint">Section</dt><dd>{source.section}</dd></div>}
            <div><dt className="text-xs text-faint">Supporting excerpt</dt><dd className="mt-1 rounded-md border border-line bg-ink p-3 leading-relaxed text-muted">{source.excerpt}</dd></div>
          </dl>
        </aside>)}
    </div>
  );
}
