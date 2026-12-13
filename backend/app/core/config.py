from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    database_url: str = "sqlite:///./data/app.db"
    openai_chat_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    vector_store_path: str = "./data/vector_store"
    upload_directory: str = "./data/uploads"
    chunk_size: int = 800
    chunk_overlap: int = 120
    top_k: int = 5
    max_upload_mb: int = 20
    relevance_threshold: float = 0.5
    groundedness_threshold: float = 0.8
    max_retrieval_retries: int = 2
    max_regenerations: int = 1
    allowed_extensions: tuple[str, ...] = (".pdf", ".docx", ".txt")
    secret_key: str = "change-me-in-production"
    token_ttl_minutes: int = 480
    allow_registration: bool = True
    sample_documents_dir: str = str(Path(__file__).resolve().parents[3] / "data" / "sample_documents")
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
