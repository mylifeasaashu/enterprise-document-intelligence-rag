from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Credentials(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str; token_type: str = "bearer"; email: str


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; filename: str; file_type: str; size_bytes: int; status: str; error: str | None = None
    page_count: int; chunk_count: int; sections: list[str]; uploaded_at: datetime


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] | None = Field(default=None, max_length=50)


class CitationOut(BaseModel):
    index: int; document_id: str; document_name: str; page: int; section: str | None = None
    chunk_id: str; excerpt: str


class ChatResponse(BaseModel):
    conversation_id: str; message_id: str; trace_id: str; answer: str; status: str
    citations: list[CitationOut]; retrieval_confidence: float; groundedness: float | None
    retrieval_attempts: int; regenerations: int; intent: str | None = None
    unverified_candidates: list[dict] = []


class CompareRequest(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=5)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; role: str; content: str; citations: list; created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str; title: str; created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
