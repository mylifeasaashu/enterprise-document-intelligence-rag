import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.core.config import Settings
from app.database.base import Base
from app.rag.embeddings import HashEmbedder
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore
from app.services.ingestion_service import IngestionService


@pytest.fixture
def db():
    from app.models import orm  # noqa
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng, expire_on_commit=False)()
    yield s
    s.close()


@pytest.fixture
def settings(tmp_path):
    return Settings(upload_directory=str(tmp_path / "up"), vector_store_path=str(tmp_path / "vs"),
                    chunk_size=300, chunk_overlap=40, openai_api_key="")


@pytest.fixture
def stack(settings):
    emb = HashEmbedder()
    store = VectorStore(emb.dim, settings.vector_store_path)
    return IngestionService(settings, store, emb), store, HybridRetriever(store, emb)
