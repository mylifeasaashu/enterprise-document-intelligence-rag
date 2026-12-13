import type { ChatResult, Comparison, ConversationDetail, Conversation, Doc, EvalCase, EvalRun, Health, Metrics,
  Requirement, Stats, Summary, TraceDetail, TraceStep, TraceSummary } from "../types";

const TOKEN_KEY = "edi_token";
export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function detailMessage(d: unknown): string {
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => (x as { msg?: string }).msg ?? "invalid input").join("; ");
  if (d && typeof d === "object" && "message" in d) return String((d as { message: unknown }).message);
  return "Request failed";
}

function authHeaders(json = false): Record<string, string> {
  const h: Record<string, string> = {};
  const t = tokenStore.get();
  if (t) h.Authorization = `Bearer ${t}`;
  if (json) h["Content-Type"] = "application/json";
  return h;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "Cannot reach the server. Is the backend running?");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && tokenStore.get() && !path.startsWith("/auth/")) window.dispatchEvent(new Event("edi:unauthorized"));
    throw new ApiError(res.status, detailMessage(body?.detail));
  }
  return body as T;
}

const get = <T,>(p: string) => request<T>(p, { headers: authHeaders() });
const post = <T,>(p: string, body?: unknown) =>
  request<T>(p, { method: "POST", headers: authHeaders(true), body: body === undefined ? undefined : JSON.stringify(body) });

export interface ChatRequest { message: string; conversation_id?: string | null; document_ids?: string[] | null }

/** POST /chat/stream and parse server-sent events. Resolves with the final result. */
async function chatStream(body: ChatRequest, onStage: (s: TraceStep) => void, signal?: AbortSignal): Promise<ChatResult> {
  let res: Response;
  try {
    res = await fetch("/api/chat/stream", { method: "POST", headers: authHeaders(true), body: JSON.stringify(body), signal });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "Cannot reach the server. Is the backend running?");
  }
  if (!res.ok || !res.body) {
    const b = await res.json().catch(() => null);
    throw new ApiError(res.status, detailMessage(b?.detail));
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let final: ChatResult | null = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) !== -1) {
      const raw = buf.slice(0, i); buf = buf.slice(i + 2);
      if (!raw.startsWith("data: ")) continue;
      const ev = JSON.parse(raw.slice(6));
      if (ev.type === "stage") onStage(ev.step as TraceStep);
      else if (ev.type === "final") final = ev.result as ChatResult;
      else if (ev.type === "error") throw new ApiError(ev.status ?? 500, String(ev.detail));
    }
  }
  if (!final) throw new ApiError(500, "The response ended before an answer was produced.");
  return final;
}

export const api = {
  login: (email: string, password: string) => post<{ access_token: string; email: string }>("/auth/login", { email, password }),
  register: (email: string, password: string) => post<{ access_token: string; email: string }>("/auth/register", { email, password }),
  health: () => request<Health>("/health"),
  stats: () => get<Stats>("/stats"),
  documents: (p: { search?: string; status?: string } = {}) => {
    const q = new URLSearchParams(); if (p.search) q.set("search", p.search); if (p.status) q.set("status", p.status);
    return get<Doc[]>(`/documents${q.size ? `?${q}` : ""}`);
  },
  upload: (file: File) => {
    const fd = new FormData(); fd.append("file", file);
    return request<Doc>("/documents/upload", { method: "POST", headers: authHeaders(), body: fd });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE", headers: authHeaders() }),
  reindex: (id: string) => post<Doc>(`/documents/${id}/reindex`),
  summarize: (id: string) => post<Summary>(`/documents/${id}/summarize`),
  requirements: (id: string) => post<{ items: Requirement[] }>(`/documents/${id}/requirements`),
  compare: (ids: string[]) => post<Comparison>("/documents/compare", { document_ids: ids }),
  conversations: () => get<Conversation[]>("/conversations"),
  conversation: (id: string) => get<ConversationDetail>(`/conversations/${id}`),
  chatStream,
  traces: () => get<TraceSummary[]>("/traces"),
  trace: (id: string) => get<TraceDetail>(`/traces/${id}`),
  evaluations: () => get<EvalRun[]>("/evaluations"),
  runEvaluation: () => post<{ id: string; created_at: string; metrics: Metrics; cases: EvalCase[] }>("/evaluations/run"),
};
