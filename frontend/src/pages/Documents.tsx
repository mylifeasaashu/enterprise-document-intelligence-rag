import { useRef, useState, type DragEvent } from "react";
import { api } from "../services/api";
import { useAsync, useDebounced } from "../hooks/useAsync";
import { Badge, Card, Empty, ErrorNote, PageHeader, Spinner, fmtBytes, fmtDate } from "../components/ui";

interface UploadNote { name: string; ok: boolean; message: string }

export default function Documents() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const q = useDebounced(search);
  const { data: docs, error, loading, reload } = useAsync(() => api.documents({ search: q, status }), [q, status]);
  const [notes, setNotes] = useState<UploadNote[]>([]);
  const [uploading, setUploading] = useState(false);
  const [drag, setDrag] = useState(false);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function upload(files: FileList | File[]) {
    setUploading(true); const out: UploadNote[] = [];
    for (const f of Array.from(files)) {
      try {
        const d = await api.upload(f);
        out.push(d.status === "ready" ? { name: f.name, ok: true, message: `Indexed ${d.chunk_count} passages` }
          : { name: f.name, ok: false, message: d.error ?? "Processing failed" });
      } catch (e) { out.push({ name: f.name, ok: false, message: (e as Error).message }); }
    }
    setNotes(out); setUploading(false); reload();
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); if (e.dataTransfer.files.length) void upload(e.dataTransfer.files); };

  async function act(id: string, fn: () => Promise<unknown>) {
    setBusyId(id); setActionError(null);
    try { await fn(); reload(); } catch (e) { setActionError((e as Error).message); } finally { setBusyId(null); setConfirm(null); }
  }

  return (
    <div className="mx-auto max-w-5xl p-6 md:p-8">
      <PageHeader title="Documents" subtitle="Upload PDF, DOCX or TXT files. Each is parsed, split into passages that keep their page and section, and indexed." />
      <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
        className={`rounded-lg border border-dashed px-6 py-8 text-center transition-colors ${drag ? "border-emerald bg-emerald-dim/40" : "border-line-strong bg-panel"}`}>
        <p className="text-sm text-text">Drop files here, or</p>
        <button className="btn-ghost mt-3" onClick={() => input.current?.click()} disabled={uploading}>Choose files</button>
        <input ref={input} type="file" multiple hidden accept=".pdf,.docx,.txt" aria-label="Upload documents"
          onChange={(e) => { if (e.target.files?.length) void upload(e.target.files); e.target.value = ""; }} />
        <p className="mt-3 text-xs text-faint">PDF, DOCX, TXT · up to 20 MB each · duplicates are detected by content</p>
        {uploading && <div className="mt-3"><Spinner label="Uploading and indexing" /></div>}
      </div>
      {notes.length > 0 && (
        <ul className="mt-3 space-y-1.5" aria-live="polite">
          {notes.map((n, i) => <li key={i} className={`rounded-md px-3 py-2 text-sm ${n.ok ? "bg-emerald-dim/60 text-emerald-soft" : "bg-danger-dim/60 text-danger"}`}>
            <span className="font-medium">{n.name}</span>: {n.message}</li>)}
        </ul>)}

      <Card className="mt-6" title="Library" action={
        <div className="flex gap-2">
          <input className="input !w-48" placeholder="Search by name" aria-label="Search documents" value={search} onChange={(e) => setSearch(e.target.value)} />
          <select className="input !w-32" aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option><option value="ready">Ready</option><option value="processing">Processing</option><option value="failed">Failed</option></select>
        </div>}>
        {actionError && <div className="mb-3"><ErrorNote message={actionError} /></div>}
        {error ? <ErrorNote message={error} onRetry={reload} /> : loading && !docs ? <Spinner label="Loading" /> :
          !docs?.length ? <Empty>{q || status ? "No documents match these filters." : "No documents yet. Upload one to get started."}</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-muted"><tr className="border-b border-line">
                <th className="pb-2 pr-4 font-normal">Name</th><th className="pb-2 pr-4 font-normal">Type</th><th className="pb-2 pr-4 font-normal">Size</th>
                <th className="pb-2 pr-4 font-normal">Uploaded</th><th className="pb-2 pr-4 font-normal">Status</th><th className="pb-2 font-normal"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody className="divide-y divide-line">
                {docs.map((d) => (
                  <tr key={d.id}>
                    <td className="max-w-[16rem] py-3 pr-4"><div className="truncate font-medium" title={d.filename}>{d.filename}</div>
                      <div className="text-xs text-faint">{d.status === "ready" ? `${d.page_count} p · ${d.chunk_count} passages` : d.error}</div></td>
                    <td className="py-3 pr-4 uppercase text-muted">{d.file_type}</td>
                    <td className="py-3 pr-4 tabular-nums text-muted">{fmtBytes(d.size_bytes)}</td>
                    <td className="py-3 pr-4 text-muted">{fmtDate(d.uploaded_at)}</td>
                    <td className="py-3 pr-4"><Badge>{d.status}</Badge></td>
                    <td className="whitespace-nowrap py-3 text-right">
                      {confirm === d.id ? (<>
                        <button className="btn-danger !py-1" disabled={busyId === d.id} onClick={() => void act(d.id, () => api.deleteDocument(d.id))}>Confirm delete</button>
                        <button className="btn !py-1 text-muted" onClick={() => setConfirm(null)}>Cancel</button></>) : (<>
                        {d.status === "ready" && <button className="btn !py-1 text-muted hover:text-text" disabled={busyId === d.id} onClick={() => void act(d.id, () => api.reindex(d.id))}>Re-index</button>}
                        <button className="btn !py-1 text-muted hover:text-danger" onClick={() => setConfirm(d.id)} aria-label={`Delete ${d.filename}`}>Delete</button></>)}
                    </td>
                  </tr>))}
              </tbody>
            </table>
          </div>)}
      </Card>
    </div>
  );
}
