import re

from app.agents import prompts
from app.agents.state import AgentDeps, AgentState
from app.agents.tracing import traced
from app.rag.llm import NOT_FOUND, parse_json
from app.rag.text_utils import CITE_RE, content_tokens, coverage, numbers, split_sentences

NO_ANSWER = "The uploaded documents do not contain enough information to answer this question."
FALLBACK = ("I couldn't produce an answer that is fully supported by the uploaded documents, so I'm not "
            "providing one rather than risk an unsupported claim.")


def make_generate(d: AgentDeps):
    @traced("answer_generation")
    def node(state: AgentState):
        ctxs = state["contexts"][:8]
        user = f"Question: {state['rewritten_query']}\n{prompts.build_context_block(ctxs)}"
        if state.get("unsupported"):
            user += "\nYour previous answer had unsupported claims; remove them: " + "; ".join(state["unsupported"])
        raw = d.llm.complete("answer", prompts.ANSWER, user,
                             {"query": state["rewritten_query"], "passages": [c["text"] for c in ctxs]}).strip()
        regen = state.get("regen_count", 0) + (1 if state.get("unsupported") else 0)
        if raw.startswith(NOT_FOUND):
            return {"raw_answer": NOT_FOUND, "answer": NO_ANSWER, "citations": [], "used_contexts": ctxs,
                    "regen_count": regen, "_details": {"not_found": True}}
        # Citation validation: only markers pointing at real passages survive; nothing is invented.
        valid, invalid = [], []
        for n in dict.fromkeys(int(m) for m in CITE_RE.findall(raw)):
            (valid if 1 <= n <= len(ctxs) else invalid).append(n)
        cleaned = CITE_RE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", raw)
        cites = [{"index": n, "document_id": ctxs[n - 1]["document_id"], "document_name": ctxs[n - 1]["document_name"],
                  "page": ctxs[n - 1]["page"], "section": ctxs[n - 1].get("section"),
                  "chunk_id": ctxs[n - 1]["chunk_id"], "excerpt": ctxs[n - 1]["text"][:300]} for n in valid]
        return {"raw_answer": raw, "answer": cleaned, "citations": cites, "invalid_citations": invalid,
                "used_contexts": ctxs, "regen_count": regen,
                "_details": {"citations": valid, "invalid_citations": invalid}}
    return node


def make_verify(d: AgentDeps):
    @traced("hallucination_verification")
    def node(state: AgentState):
        if state["raw_answer"] == NOT_FOUND:
            return {"verification": {"score": 1.0, "claims": []}, "unsupported": []}
        ctxs, claims = state["used_contexts"], []
        for s in split_sentences(state["answer"]):
            idx = [int(n) for n in CITE_RE.findall(s)]
            claims.append({"claim": CITE_RE.sub("", s).strip(), "cited": idx,
                           "evidence": " ".join(ctxs[i - 1]["text"] for i in idx if 1 <= i <= len(ctxs))})
        llm = parse_json(d.llm.complete("verify", prompts.VERIFY, str(claims), {"claims": claims})) or {}
        llm_ok = {c.get("i"): bool(c.get("supported")) for c in llm.get("claims", [])}
        results, bad = [], []
        for i, c in enumerate(claims):
            if not c["cited"]:
                ok, why = False, "no valid citation"
            elif not numbers(c["claim"]) <= numbers(c["evidence"]):  # hard rule: figures must appear in the source
                ok, why = False, "figure not found in cited passage"
            elif i in llm_ok:
                ok, why = llm_ok[i], "llm verdict"
            else:
                ok = coverage(content_tokens(c["claim"]), c["evidence"]) >= 0.5; why = "lexical fallback"
            results.append({"claim": c["claim"], "supported": ok, "reason": why})
            if not ok:
                bad.append(c["claim"])
        score = sum(r["supported"] for r in results) / len(results) if results else 0.0
        return {"verification": {"score": round(score, 3), "claims": results}, "unsupported": bad,
                "_details": {"groundedness": round(score, 3), "unsupported": len(bad)}}
    return node


def make_fallback(d: AgentDeps):
    @traced("fallback")
    def node(state: AgentState):
        reason = state.get("error") or ("insufficient_retrieval" if not state.get("sufficient") else "ungrounded_answer")
        msg = NO_ANSWER if reason == "insufficient_retrieval" else FALLBACK
        if state.get("error"):
            msg = "Something went wrong while processing your question. Please try again."
        return {"answer": msg, "citations": [], "_event": "fallback", "_details": {"reason": reason}}
    return node


def make_respond(d: AgentDeps):
    @traced("response")
    def node(state: AgentState):
        trace = state.get("trace", [])
        fell_back = any(t.get("event") == "fallback" for t in trace)
        status = ("error" if state.get("error") else "fallback" if fell_back else
                  "no_answer" if state.get("raw_answer") == NOT_FOUND else "answered")
        cands = [] if status == "answered" else [
            {"document_name": c["document_name"], "page": c["page"], "excerpt": c["text"][:200]}
            for c in state.get("contexts", [])[:3]]
        return {"final": {
            "answer": state["answer"], "status": status, "citations": state.get("citations", []),
            "retrieval_confidence": state.get("relevance_score", 0.0),
            "groundedness": (state.get("verification") or {}).get("score"),
            "retrieval_attempts": state.get("retrieval_attempts", 0), "regenerations": state.get("regen_count", 0),
            "intent": state.get("intent"), "unverified_candidates": cands}}
    return node
