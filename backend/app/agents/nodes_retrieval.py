from app.agents import prompts
from app.agents.state import AgentDeps, AgentState
from app.agents.tracing import traced
from app.rag.llm import parse_json
from app.rag.text_utils import content_tokens, coverage


def _ctx(h) -> dict:
    return {**h.chunk, "score": h.score, "semantic_score": h.semantic_score, "keyword_score": h.keyword_score}


def make_retrieve(d: AgentDeps):
    @traced("retrieval")
    def node(state: AgentState):
        attempt, k = state.get("retrieval_attempts", 0), d.settings.top_k
        base, kws = state["rewritten_query"], state.get("keywords") or []
        # Escalating strategy: precise -> keyword-focused and wider -> widest with original wording.
        strategy, queries, k = (("initial", [base] + state.get("subquestions", []), k) if attempt == 0 else
                                ("keywords_wider", [" ".join(kws) or base], k * 2) if attempt == 1 else
                                ("widest", [state["query"]], k * 3))
        merged = {c["chunk_id"]: c for c in state.get("contexts", [])}
        for q in queries:
            for h in d.search_fn(q, k, state.get("filters")):
                c = _ctx(h)
                if c["chunk_id"] not in merged or c["score"] > merged[c["chunk_id"]]["score"]:
                    merged[c["chunk_id"]] = c
        contexts = sorted(merged.values(), key=lambda c: c["score"], reverse=True)[:12]
        return {"contexts": contexts, "retrieval_attempts": attempt + 1,
                "_event": "retry" if attempt else None,
                "_details": {"attempt": attempt + 1, "strategy": strategy, "queries": queries,
                             "hits": len(contexts), "top_semantic": max((c["semantic_score"] for c in contexts), default=0)}}
    return node


def make_evaluate(d: AgentDeps):
    @traced("relevance_evaluation")
    def node(state: AgentState):
        ctxs = state.get("contexts", [])[: d.settings.top_k]
        qt = content_tokens(" ".join([state["rewritten_query"], *state.get("subquestions", [])]))
        cov = coverage(qt, " ".join(c["text"] for c in ctxs)) if ctxs else 0.0
        verdict = {"sufficient": False}
        if ctxs and cov >= d.settings.relevance_threshold:  # LLM is only consulted once the cheap gate passes
            user = f"Question: {state['rewritten_query']}\n{prompts.build_context_block(ctxs)}"
            verdict = parse_json(d.llm.complete("evaluate", prompts.EVALUATE, user,
                                                {"coverage": cov})) or {"sufficient": True}
        ok = bool(ctxs) and cov >= d.settings.relevance_threshold and bool(verdict.get("sufficient"))
        return {"relevance_score": round(cov, 3), "sufficient": ok,
                "_details": {"coverage": round(cov, 3), "threshold": d.settings.relevance_threshold, "sufficient": ok}}
    return node
