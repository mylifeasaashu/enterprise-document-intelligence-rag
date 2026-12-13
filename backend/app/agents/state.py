import operator
from dataclasses import dataclass
from typing import Annotated, Any, Callable, TypedDict

from app.core.config import Settings
from app.rag.llm import LLM


class AgentState(TypedDict, total=False):
    query: str
    history: list[dict]
    filters: dict | None
    intent: str
    rewritten_query: str
    keywords: list[str]
    entities: list[str]
    subquestions: list[str]
    contexts: list[dict]
    retrieval_attempts: int
    relevance_score: float
    sufficient: bool
    used_contexts: list[dict]
    raw_answer: str
    answer: str
    citations: list[dict]
    invalid_citations: list[int]
    verification: dict
    regen_count: int
    unsupported: list[str]
    error: str
    final: dict
    trace: Annotated[list[dict], operator.add]


@dataclass
class AgentDeps:
    llm: LLM
    search_fn: Callable[..., list]  # (query, top_k, filters) -> list[Hit]
    settings: Settings
