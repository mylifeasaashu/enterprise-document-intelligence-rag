import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import prompts
from app.core.config import Settings
from app.models.orm import Document
from app.rag.llm import LLM, parse_json
from app.rag.retriever import HybridRetriever
from app.rag.text_utils import split_sentences
from app.rag.vector_store import VectorStore
from app.services.ingestion_service import IngestionService
from app.tools.base import Tool, ToolError, ToolRegistry

MAX_SUMMARY_CHUNKS = 12


@dataclass
class ToolContext:
    db: Session
    store: VectorStore
    retriever: HybridRetriever
    ingestion: IngestionService
    llm: LLM
    settings: Settings


# ---------- schemas ----------
class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=30)
    filters: dict[str, Any] | None = None


class SearchHit(BaseModel):
    chunk_id: str; document_id: str; document_name: str; page: int; section: str | None = None
    text: str; score: float; semantic_score: float; keyword_score: float


class SearchOut(BaseModel):
    hits: list[SearchHit]


class DocIdIn(BaseModel):
    document_id: str = Field(min_length=1, max_length=64)


class DocumentInfo(BaseModel):
    id: str; filename: str; file_type: str; size_bytes: int; status: str
    page_count: int; chunk_count: int; sections: list[str]; uploaded_at: datetime


class SectionIn(DocIdIn):
    section: str = Field(min_length=1, max_length=200)


class SectionPassage(BaseModel):
    page: int; section: str | None; text: str


class SectionOut(BaseModel):
    document_id: str; passages: list[SectionPassage]


class CompareIn(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=5)


class CompareOut(BaseModel):
    documents: list[dict[str, str]]
    similarities: list[str]
    differences: dict[str, list[str]]
    sampled: bool


class SummarizeOut(BaseModel):
    document_id: str; summary: str; key_points: list[str]; pages_covered: list[int]; sampled: bool


class Empty(BaseModel):
    pass


class ListOut(BaseModel):
    documents: list[DocumentInfo]


class DeleteOut(BaseModel):
    document_id: str; deleted: bool


class Requirement(BaseModel):
    type: str  # obligation | prohibition | deadline
    text: str; page: int; section: str | None = None; deadline: str | None = None


class RequirementsOut(BaseModel):
    document_id: str; items: list[Requirement]


# ---------- implementations ----------
PROHIBIT = re.compile(r"\b(must not|shall not|may not|prohibited|not permitted|forbidden)\b", re.I)
OBLIGE = re.compile(r"\b(must|shall|required to|responsible for|obligated to)\b", re.I)
DEADLINE = re.compile(
    r"(within \d+ (?:business |calendar )?(?:days?|hours?|weeks?|months?|years?)|annually|quarterly|monthly|"
    r"every \d+ \w+|no later than [^.,;]+|by \w+ \d{1,2},? \d{4}|\d+ (?:days?|years?) (?:after|before|prior to)[^.,;]*)", re.I)


def _doc(ctx: ToolContext, document_id: str) -> Document:
    doc = ctx.db.get(Document, document_id)
    if not doc:
        raise ToolError("not_found", f"Document {document_id} not found", 404)
    return doc


def _chunks(ctx: ToolContext, document_id: str) -> list[dict]:
    return sorted((c for c in ctx.store.chunks if c["document_id"] == document_id), key=lambda c: c["chunk_index"])


def _sample(chunks: list[dict]) -> tuple[list[dict], bool]:
    if len(chunks) <= MAX_SUMMARY_CHUNKS:
        return chunks, False
    step = len(chunks) / MAX_SUMMARY_CHUNKS
    return [chunks[int(i * step)] for i in range(MAX_SUMMARY_CHUNKS)], True  # evenly spaced sample, flagged to caller


def build_registry(ctx: ToolContext) -> ToolRegistry:
    def search(a: SearchIn) -> SearchOut:
        hits = ctx.retriever.search(a.query, a.top_k, a.filters)
        return SearchOut(hits=[SearchHit(**{k: h.chunk.get(k) for k in SearchHit.model_fields if k in h.chunk},
                                         score=h.score, semantic_score=h.semantic_score,
                                         keyword_score=h.keyword_score) for h in hits])

    def metadata(a: DocIdIn) -> DocumentInfo:
        return DocumentInfo.model_validate(_doc(ctx, a.document_id), from_attributes=True)

    def section(a: SectionIn) -> SectionOut:
        _doc(ctx, a.document_id)
        want = a.section.lower()
        ps = [SectionPassage(page=c["page"], section=c["section"], text=c["text"]) for c in _chunks(ctx, a.document_id)
              if c["section"] and want in c["section"].lower()]
        if not ps:
            raise ToolError("not_found", f"No section matching '{a.section}'", 404)
        return SectionOut(document_id=a.document_id, passages=ps)

    def summarize(a: DocIdIn) -> SummarizeOut:
        _doc(ctx, a.document_id)
        chosen, sampled = _sample(_chunks(ctx, a.document_id))
        if not chosen:
            raise ToolError("not_ready", "Document has no indexed content", 409)
        texts = [c["text"] for c in chosen]
        user = f"Summarise:\n{prompts.build_context_block(chosen)}"
        data = parse_json(ctx.llm.complete("summarize", prompts.SUMMARIZE, user, {"passages": texts})) or {}
        if not data.get("summary"):
            raise ToolError("llm_failure", "Summarisation failed", 502)
        return SummarizeOut(document_id=a.document_id, summary=data["summary"], sampled=sampled,
                            key_points=[str(x) for x in data.get("key_points", [])],
                            pages_covered=sorted({c["page"] for c in chosen}))

    def compare(a: CompareIn) -> CompareOut:
        docs, texts, sampled = [], {}, False
        for did in dict.fromkeys(a.document_ids):
            d = _doc(ctx, did)
            chosen, s = _sample(_chunks(ctx, did)); sampled |= s
            docs.append({"id": d.id, "name": d.filename}); texts[d.filename] = "\n".join(c["text"] for c in chosen)
        if len(docs) < 2:
            raise ToolError("invalid_arguments", "Provide at least two distinct documents", 422)
        user = "Compare:\n" + "\n".join(f'<document name="{prompts.escape_passage(n)}">{prompts.escape_passage(t)}</document>'
                                         for n, t in texts.items())
        data = parse_json(ctx.llm.complete("compare", prompts.COMPARE, user, {"docs": texts})) or {}
        diffs = data.get("differences", {})
        return CompareOut(documents=docs, similarities=[str(x) for x in data.get("similarities", [])],
                          differences={k: [str(x) for x in v] for k, v in diffs.items()} if isinstance(diffs, dict) else {},
                          sampled=sampled)

    def list_docs(_: Empty) -> ListOut:
        rows = ctx.db.query(Document).order_by(Document.uploaded_at.desc()).all()
        return ListOut(documents=[DocumentInfo.model_validate(r, from_attributes=True) for r in rows])

    def delete(a: DocIdIn) -> DeleteOut:
        if not ctx.ingestion.delete(ctx.db, a.document_id):
            raise ToolError("not_found", f"Document {a.document_id} not found", 404)
        return DeleteOut(document_id=a.document_id, deleted=True)

    def requirements(a: DocIdIn) -> RequirementsOut:
        # Deterministic pattern extraction (no LLM): every item is a verbatim sentence from the document.
        _doc(ctx, a.document_id)
        seen, items = set(), []
        for c in _chunks(ctx, a.document_id):
            for s in split_sentences(c["text"]):
                key = re.sub(r"\W+", " ", s.lower()).strip()
                if key in seen or not (OBLIGE.search(s) or PROHIBIT.search(s) or DEADLINE.search(s)):
                    continue
                seen.add(key)
                dl = DEADLINE.search(s)
                kind = "prohibition" if PROHIBIT.search(s) else "deadline" if dl else "obligation"
                items.append(Requirement(type=kind, text=s, page=c["page"], section=c["section"],
                                         deadline=dl.group(0) if dl else None))
        return RequirementsOut(document_id=a.document_id, items=items)

    reg = ToolRegistry()
    for t in [
        Tool("search_documents", "Hybrid semantic + keyword search over indexed chunks.", SearchIn, SearchOut, search),
        Tool("get_document_metadata", "Metadata for one document.", DocIdIn, DocumentInfo, metadata),
        Tool("retrieve_document_section", "Passages under a named section heading.", SectionIn, SectionOut, section),
        Tool("compare_documents", "Compare 2-5 documents.", CompareIn, CompareOut, compare),
        Tool("summarize_document", "Summarise one document.", DocIdIn, SummarizeOut, summarize),
        Tool("list_uploaded_documents", "List all documents.", Empty, ListOut, list_docs),
        Tool("extract_requirements", "Extract obligations, prohibitions and deadlines.", DocIdIn, RequirementsOut, requirements),
        Tool("delete_document", "Permanently delete a document and its index entries.", DocIdIn, DeleteOut, delete, destructive=True),
    ]:
        reg.register(t)
    return reg
