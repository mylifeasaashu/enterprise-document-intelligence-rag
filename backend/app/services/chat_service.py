import json
import logging
import time

from app.agents.graph import AgentRunner
from app.agents.state import AgentDeps
from app.models.orm import AgentTrace, Conversation, Message, QueryLog
from app.rag.retriever import Hit
from app.schemas.api import ChatRequest
from app.services.context import AppContext
from app.tools.base import ToolError
from app.tools.document_tools import ToolContext, build_registry

log = logging.getLogger("chat")


def chat_events(ctx: AppContext, user_id: str, req: ChatRequest):
    """Generator of stage events followed by one final (or error) event. Owns its own DB session."""
    db = ctx.SessionLocal()
    try:
        conv = db.get(Conversation, req.conversation_id) if req.conversation_id else None
        if req.conversation_id and (not conv or conv.user_id != user_id):
            yield {"type": "error", "status": 404, "detail": "Conversation not found"}; return
        if not conv:
            conv = Conversation(user_id=user_id, title=req.message[:60]); db.add(conv); db.flush()
        history = [{"role": m.role, "content": m.content} for m in conv.messages[-6:]]
        db.add(Message(conversation_id=conv.id, role="user", content=req.message)); db.commit()

        registry = build_registry(ToolContext(db, ctx.store, ctx.retriever, ctx.ingestion, ctx.llm, ctx.settings))

        def search_fn(query, top_k, filters):  # the agent reaches retrieval only through the tool registry
            out = registry.call("search_documents", {"query": query, "top_k": top_k, "filters": filters})
            return [Hit({k: v for k, v in h.items() if k not in ("score", "semantic_score", "keyword_score")},
                        h["score"], h["semantic_score"], h["keyword_score"]) for h in out["hits"]]

        runner = AgentRunner(AgentDeps(ctx.llm, search_fn, ctx.settings))
        filters = {"document_id": req.document_ids} if req.document_ids else None
        t0, result = time.perf_counter(), None
        log.info("user_query", extra={"conversation_id": conv.id, "query_chars": len(req.message), "query": req.message[:500]})
        try:
            for ev in runner.stream(req.message, history, filters):
                if ev["type"] == "stage":
                    yield ev
                else:
                    result = ev["result"]
        except ToolError as e:
            log.error("tool_error", extra={"code": e.code})
            yield {"type": "error", "status": 500, "detail": "Retrieval failed"}; return
        ms = int((time.perf_counter() - t0) * 1000)
        trace = result["trace"] + registry.call_log
        msg = Message(conversation_id=conv.id, role="assistant", content=result["answer"], citations=result["citations"])
        qlog = QueryLog(conversation_id=conv.id, query=req.message, answer_status=result["status"],
                        retrieval_confidence=result["retrieval_confidence"], groundedness=result["groundedness"], duration_ms=ms)
        db.add_all([msg, qlog]); db.flush()
        db.add(AgentTrace(query_log_id=qlog.id, steps=trace, retry_count=max(result["retrieval_attempts"] - 1, 0),
                          fallback_used=result["status"] in {"fallback", "error"}))
        db.commit()
        log.info("final_response", extra={"status": result["status"], "duration_ms": ms, "trace_id": qlog.id,
                                          "retries": result["retrieval_attempts"] - 1})
        final = {k: v for k, v in result.items() if k != "trace"}
        yield {"type": "final", "result": {**final, "conversation_id": conv.id, "message_id": msg.id, "trace_id": qlog.id}}
    finally:
        db.close()


def run_chat(ctx: AppContext, user_id: str, req: ChatRequest) -> dict:
    last = None
    for ev in chat_events(ctx, user_id, req):
        last = ev
    return last


def sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, default=str)}\n\n"
