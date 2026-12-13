import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.database.base import Base, make_engine
from app.models import orm  # noqa: F401
from app.rag.embeddings import HashEmbedder, get_embedder
from app.rag.llm import LLM, MockLLM, OpenAILLM
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore
from app.services.context import AppContext
from app.services.ingestion_service import IngestionService
from app.tools.base import ToolError
from sqlalchemy.orm import sessionmaker

log = logging.getLogger("app")


def create_app(settings: Settings | None = None, llm: LLM | None = None, embedder=None, engine=None) -> FastAPI:
    settings = settings or get_settings()
    engine = engine or make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    embedder = embedder or get_embedder()
    store = VectorStore(embedder.dim, settings.vector_store_path)
    llm_mode = "mock" if llm or not settings.openai_api_key else "openai"
    llm = llm or (OpenAILLM(settings.openai_chat_model, settings.openai_api_key) if settings.openai_api_key else MockLLM())
    ctx = AppContext(settings, sessionmaker(bind=engine, expire_on_commit=False, autoflush=False), store, embedder,
                     HybridRetriever(store, embedder), IngestionService(settings, store, embedder), llm, llm_mode,
                     "hash" if isinstance(embedder, HashEmbedder) else "openai")

    app = FastAPI(title="Enterprise Document Intelligence & Agentic RAG", version="0.1.0")
    app.state.ctx = ctx
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(ToolError)
    async def tool_error(_: Request, e: ToolError):
        return JSONResponse({"detail": e.message, "code": e.code}, status_code=e.status)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, e: Exception):
        log.error("unhandled_error", extra={"error_type": type(e).__name__})
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    app.include_router(router)
    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    setup_logging()
    s = get_settings()
    if s.secret_key == "change-me-in-production":
        log.warning("insecure_default_secret_key")
    return create_app(s)
