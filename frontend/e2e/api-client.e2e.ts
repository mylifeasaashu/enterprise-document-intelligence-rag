// Run via `npm run e2e` (bundled to frontend/.e2e.mjs, so data/ is one level up). Needs backend on :8000 and `npm run dev`.
import { readFileSync } from "node:fs";
const store = new Map<string, string>();
(globalThis as any).localStorage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k) };
(globalThis as any).window = { dispatchEvent: () => true };
const realFetch = globalThis.fetch;
globalThis.fetch = ((u: any, i: any) => realFetch(typeof u === "string" && u.startsWith("/") ? "http://127.0.0.1:5173" + u : u, i)) as typeof fetch;
import { api, tokenStore, ApiError } from "../src/services/api";

let failed = 0;
const check = (name: string, ok: boolean, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  " + extra : ""}`); if (!ok) failed++; };
const D = new URL("../data/sample_documents/", import.meta.url).pathname;
const file = (n: string) => new File([readFileSync(D + n)], n, { type: "text/plain" });

const r = await api.register("e2e@corp.com", "password123"); tokenStore.set(r.access_token);
check("register + token stored", !!tokenStore.get());
const a = await api.upload(file("vendor_services_agreement.txt")); const b = await api.upload(file("information_security_policy.txt"));
check("upload indexes documents", a.status === "ready" && b.status === "ready", `${a.chunk_count}+${b.chunk_count} chunks`);
try { await api.upload(file("vendor_services_agreement.txt")); check("duplicate rejected", false); }
catch (e) { check("duplicate -> 409 with readable message", e instanceof ApiError && e.status === 409 && e.message === "Document already uploaded", (e as Error).message); }
try { await api.upload(new File(["x"], "bad.exe")); check("bad type rejected", false); } catch (e) { check("bad type -> 415", (e as ApiError).status === 415, (e as Error).message); }
check("list + search filter", (await api.documents()).length === 2 && (await api.documents({ search: "vendor" })).length === 1);

const stages: string[] = [];
const res = await api.chatStream({ message: "How long does the vendor have to notify the client of a security incident?" }, (s) => stages.push(s.node));
check("SSE stages arrive in order", stages.slice(0, 3).join() === "query_understanding,planning,retrieval", stages.join(" > "));
check("answer cites correct doc/page", res.status === "answered" && res.citations[0]?.document_id === a.id && res.citations[0].page === 1 && res.answer.includes("72 hours"), res.answer.slice(0, 60));
const follow = await api.chatStream({ message: "Why is that required?", conversation_id: res.conversation_id }, () => {});
check("follow-up keeps conversation", follow.conversation_id === res.conversation_id);
const unans = await api.chatStream({ message: "What is the policy on cryptocurrency payments?" }, () => {});
check("unsupported question declines w/o citations", unans.citations.length === 0 && unans.status !== "answered", unans.status);
const scoped = await api.chatStream({ message: "How quickly must incidents be reported?", document_ids: [b.id] }, () => {});
check("document scope respected", scoped.citations.every((c) => c.document_id === b.id) && scoped.citations.length > 0);
try { await api.chatStream({ message: "hi", conversation_id: "nope" }, () => {}); check("bad conversation id", false); } catch (e) { check("bad conversation -> 404", (e as ApiError).status === 404); }

const conv = await api.conversation(res.conversation_id);
check("conversation persisted", conv.messages.length === 4 && conv.messages[1].citations.length > 0);
const tr = await api.trace(res.trace_id);
check("trace has stages + tool call", tr.steps.some((s) => s.node === "retrieval") && tr.steps.some((s) => s.node === "tool:search_documents"));
const st = await api.stats();
check("stats reflect activity", st.documents_ready === 2 && st.queries_total >= 3, JSON.stringify(st.queries_by_status));
check("summarize", (await api.summarize(a.id)).summary.length > 0);
const rq = (await api.requirements(a.id)).items;
check("requirements typed + paged", rq.length > 0 && rq.every((x) => x.page >= 1), [...new Set(rq.map((x) => x.type))].join());
check("compare", Object.keys((await api.compare([a.id, b.id])).differences).length === 2);
const ev = await api.runEvaluation(); check("evaluation run", ev.cases.length === 14 && (await api.evaluations()).length === 1, `hit@5=${ev.metrics.hit_rate_at_5}`);
await api.deleteDocument(a.id);
check("delete removes doc", (await api.documents()).length === 1);
tokenStore.clear();
try { await api.documents(); check("unauthenticated rejected", false); } catch (e) { check("unauthenticated -> 401", (e as ApiError).status === 401); }
console.log(failed ? `\n${failed} FAILED` : "\nall passed"); process.exit(failed ? 1 : 0);
