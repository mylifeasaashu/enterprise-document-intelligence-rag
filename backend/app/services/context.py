from dataclasses import dataclass
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.rag.embeddings import Embedder
from app.rag.llm import LLM
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore
from app.services.ingestion_service import IngestionService


@dataclass
class AppContext:
    settings: Settings
    SessionLocal: sessionmaker
    store: VectorStore
    embedder: Embedder
    retriever: HybridRetriever
    ingestion: IngestionService
    llm: LLM
    llm_mode: str
    embedding_mode: str
