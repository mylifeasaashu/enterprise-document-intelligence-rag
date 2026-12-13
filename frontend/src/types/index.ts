export interface Doc {
  id: string; filename: string; file_type: string; size_bytes: number; status: "processing" | "ready" | "failed";
  error?: string | null; page_count: number; chunk_count: number; sections: string[]; uploaded_at: string;
}
export interface Citation {
  index: number; document_id: string; document_name: string; page: number; section?: string | null;
  chunk_id: string; excerpt: string;
}
export interface Candidate { document_name: string; page: number; excerpt: string }
export interface ChatResult {
  conversation_id: string; message_id: string; trace_id: string; answer: string;
  status: "answered" | "no_answer" | "fallback" | "error"; citations: Citation[];
  retrieval_confidence: number; groundedness: number | null; retrieval_attempts: number; regenerations: number;
  intent?: string | null; unverified_candidates: Candidate[];
}
export interface TraceStep {
  node: string; status: string; duration_ms: number; details: Record<string, unknown>; event?: string;
}
export interface Conversation { id: string; title: string; created_at: string }
export interface StoredMessage { id: string; role: "user" | "assistant"; content: string; citations: Citation[]; created_at: string }
export interface ConversationDetail extends Conversation { messages: StoredMessage[] }
export interface RecentQuery { id: string; query: string; status: string; duration_ms: number; created_at: string }
export interface Stats {
  documents_total: number; documents_ready: number; documents_failed: number; queries_total: number;
  queries_by_status: Record<string, number>; avg_groundedness: number | null;
  avg_retrieval_confidence: number | null; avg_duration_ms: number | null; recent: RecentQuery[];
}
export interface TraceSummary extends RecentQuery { groundedness: number | null }
export interface TraceDetail {
  id: string; query: string; status: string; duration_ms: number; retrieval_confidence: number | null;
  groundedness: number | null; retry_count: number; fallback_used: boolean; steps: TraceStep[]; created_at: string;
}
export interface Health { status: string; database: boolean; vector_chunks: number; llm_mode: "mock" | "openai"; embedding_mode: "hash" | "openai" }
export interface Summary { document_id: string; summary: string; key_points: string[]; pages_covered: number[]; sampled: boolean }
export interface Requirement { type: "obligation" | "prohibition" | "deadline"; text: string; page: number; section?: string | null; deadline?: string | null }
export interface Comparison {
  documents: { id: string; name: string }[]; similarities: string[]; differences: Record<string, string[]>; sampled: boolean;
}
export type Metrics = Record<string, number | null>;
export interface EvalRun { id: string; run_name: string; metrics: Metrics; num_cases: number; created_at: string }
export interface EvalCase {
  id: string; question: string; answerable: boolean; status: string; answer: string;
  hit?: boolean; correct?: boolean; declined?: boolean;
}
