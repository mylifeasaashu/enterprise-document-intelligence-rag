from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func

from app.api.deps import current_user, get_ctx, get_db
from app.evaluation.runner import run_evaluation
from app.models.orm import AgentTrace, Conversation, Document, EvaluationResult, QueryLog, User
from app.schemas.api import (ChatRequest, ChatResponse, CompareRequest, ConversationDetail, ConversationOut,
                             Credentials, DocumentOut, TokenOut)
from app.services.auth import hash_password, make_token, verify_password
from app.services.chat_service import chat_events, run_chat, sse
from app.services.context import AppContext
from app.services.ingestion_service import DuplicateDocument, IngestionError
from app.tools.document_tools import ToolContext, build_registry

router = APIRouter(prefix="/api")
auth = APIRouter(prefix="/auth", tags=["auth"])
docs = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(current_user)])
chat = APIRouter(tags=["chat"])
monitor = APIRouter(tags=["monitoring"])


def _tools(ctx, db):
    return build_registry(ToolContext(db, ctx.store, ctx.retriever, ctx.ingestion, ctx.llm, ctx.settings))


# ---------- auth ----------
@auth.post("/register", response_model=TokenOut, status_code=201)
def register(body: Credentials, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    if not ctx.settings.allow_registration:
        raise HTTPException(403, "Registration is disabled")
    email = body.email.lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "Email already registered")
    u = User(email=email, password_hash=hash_password(body.password)); db.add(u); db.commit()
    return TokenOut(access_token=make_token(u.id, ctx.settings), email=u.email)


@auth.post("/login", response_model=TokenOut)
def login(body: Credentials, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    u = db.query(User).filter_by(email=body.email.lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return TokenOut(access_token=make_token(u.id, ctx.settings), email=u.email)


@auth.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email}


# ---------- documents ----------
@docs.post("/upload", response_model=DocumentOut, status_code=201)
async def upload(file: UploadFile = File(...), ctx: AppContext = Depends(get_ctx), db=Depends(get_db),
                 user: User = Depends(current_user)):
    name = Path(file.filename or "").name
    if Path(name).suffix.lower() not in ctx.settings.allowed_extensions:
        raise HTTPException(415, f"Unsupported file type. Allowed: {', '.join(ctx.settings.allowed_extensions)}")
    limit = ctx.settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds {ctx.settings.max_upload_mb} MB limit")
    try:
        return await run_in_threadpool(ctx.ingestion.ingest, db, name, data, user.id)
    except DuplicateDocument as e:
        raise HTTPException(409, {"message": "Document already uploaded", "existing_id": e.existing_id})
    except IngestionError as e:
        raise HTTPException(400, str(e))


@docs.get("", response_model=list[DocumentOut])
def list_documents(search: str | None = None, status: str | None = None, file_type: str | None = None,
                   db=Depends(get_db)):
    q = db.query(Document)
    if search:
        q = q.filter(Document.filename.ilike(f"%{search}%"))
    if status:
        q = q.filter(Document.status == status)
    if file_type:
        q = q.filter(Document.file_type == file_type.lower())
    return q.order_by(Document.uploaded_at.desc()).all()


@docs.post("/compare")
def compare(body: CompareRequest, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    return _tools(ctx, db).call("compare_documents", body.model_dump())


@docs.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, db=Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(404, "Document not found")
    return d


@docs.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    # Explicit, authenticated user action: the only path that may use the destructive tool.
    _tools(ctx, db).call("delete_document", {"document_id": document_id}, allow_destructive=True)
    return Response(status_code=204)


@docs.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex(document_id: str, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    try:
        return ctx.ingestion.reindex(db, document_id)
    except IngestionError as e:
        raise HTTPException(404, str(e))


@docs.post("/{document_id}/summarize")
def summarize(document_id: str, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    return _tools(ctx, db).call("summarize_document", {"document_id": document_id})


@docs.post("/{document_id}/requirements")
def requirements(document_id: str, ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    return _tools(ctx, db).call("extract_requirements", {"document_id": document_id})


# ---------- chat & conversations ----------
@chat.post("/chat", response_model=ChatResponse)
async def chat_endpoint(body: ChatRequest, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    ev = await run_in_threadpool(run_chat, ctx, user.id, body)
    if ev["type"] == "error":
        raise HTTPException(ev["status"], ev["detail"])
    return ev["result"]


@chat.post("/chat/stream")
def chat_stream(body: ChatRequest, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    return StreamingResponse((sse(e) for e in chat_events(ctx, user.id, body)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@chat.get("/conversations", response_model=list[ConversationOut])
def conversations(db=Depends(get_db), user: User = Depends(current_user)):
    return db.query(Conversation).filter_by(user_id=user.id).order_by(Conversation.created_at.desc()).all()


@chat.get("/conversations/{cid}", response_model=ConversationDetail)
def conversation(cid: str, db=Depends(get_db), user: User = Depends(current_user)):
    c = db.get(Conversation, cid)
    if not c or c.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return c


# ---------- monitoring, evaluation, health ----------
@monitor.get("/health")
def health(ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    try:
        db.query(func.count(Document.id)).scalar(); dbok = True
    except Exception:
        dbok = False
    return {"status": "ok" if dbok else "degraded", "database": dbok, "vector_chunks": len(ctx.store.chunks),
            "llm_mode": ctx.llm_mode, "embedding_mode": ctx.embedding_mode}


@monitor.get("/stats", dependencies=[Depends(current_user)])
def stats(db=Depends(get_db)):
    q = db.query(QueryLog)
    total = q.count()
    by_status = dict(db.query(QueryLog.answer_status, func.count()).group_by(QueryLog.answer_status).all())
    avg = lambda col: (lambda v: round(v, 3) if v is not None else None)(db.query(func.avg(col)).scalar())
    recent = q.order_by(QueryLog.created_at.desc()).limit(8).all()
    return {"documents_total": db.query(Document).count(),
            "documents_ready": db.query(Document).filter_by(status="ready").count(),
            "documents_failed": db.query(Document).filter_by(status="failed").count(),
            "queries_total": total, "queries_by_status": by_status,
            "avg_groundedness": avg(QueryLog.groundedness), "avg_retrieval_confidence": avg(QueryLog.retrieval_confidence),
            "avg_duration_ms": avg(QueryLog.duration_ms),
            "recent": [{"id": r.id, "query": r.query[:120], "status": r.answer_status, "duration_ms": r.duration_ms,
                        "created_at": r.created_at} for r in recent]}


@monitor.get("/traces", dependencies=[Depends(current_user)])
def traces(limit: int = Query(30, le=100), db=Depends(get_db)):
    rows = db.query(QueryLog).order_by(QueryLog.created_at.desc()).limit(limit).all()
    return [{"id": r.id, "query": r.query[:120], "status": r.answer_status, "duration_ms": r.duration_ms,
             "groundedness": r.groundedness, "created_at": r.created_at} for r in rows]


@monitor.get("/traces/{trace_id}", dependencies=[Depends(current_user)])
def trace_detail(trace_id: str, db=Depends(get_db)):
    q = db.get(QueryLog, trace_id)
    t = db.query(AgentTrace).filter_by(query_log_id=trace_id).first()
    if not q or not t:
        raise HTTPException(404, "Trace not found")
    return {"id": q.id, "query": q.query, "status": q.answer_status, "duration_ms": q.duration_ms,
            "retrieval_confidence": q.retrieval_confidence, "groundedness": q.groundedness,
            "retry_count": t.retry_count, "fallback_used": t.fallback_used, "steps": t.steps, "created_at": q.created_at}


@monitor.get("/evaluations", dependencies=[Depends(current_user)])
def evaluations(db=Depends(get_db)):
    rows = db.query(EvaluationResult).order_by(EvaluationResult.created_at.asc()).all()
    return [{"id": r.id, "run_name": r.run_name, "metrics": r.metrics, "num_cases": r.num_cases,
             "created_at": r.created_at} for r in rows]


@monitor.post("/evaluations/run", dependencies=[Depends(current_user)])
async def run_eval(ctx: AppContext = Depends(get_ctx), db=Depends(get_db)):
    """Runs the bundled dataset against an isolated index (does not touch uploaded documents)."""
    result = await run_in_threadpool(run_evaluation, ctx.settings, ctx.llm, ctx.embedder)
    row = EvaluationResult(run_name=f"{ctx.llm_mode}-{ctx.embedding_mode}", metrics=result["metrics"],
                           num_cases=result["metrics"]["num_cases"])
    db.add(row); db.commit()
    return {"id": row.id, "created_at": row.created_at, **result}


for r in (auth, docs, chat, monitor):
    router.include_router(r)
