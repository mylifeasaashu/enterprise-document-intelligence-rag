import pytest
from app.evaluation import metrics as M
from app.rag.llm import MockLLM
from app.tools.base import ToolError
from app.tools.document_tools import ToolContext, build_registry

TXT = b"POLICY\n\n1. Rules\nStaff must wear badges. Staff must not share passwords.\n"


def test_metric_math():
    flags = [False, True, False, True]
    assert M.precision_at_k(flags, 2) == 0.5 and M.precision_at_k(flags, 4) == 0.5
    assert M.recall_at_k(flags, 2, 4) == 1.0 and M.recall_at_k(flags, 4, 2) == 0.25
    assert M.reciprocal_rank(flags) == 0.5 and M.reciprocal_rank([False]) == 0.0
    assert M.hit_at_k(flags, 1) == 0.0 and M.hit_at_k(flags, 2) == 1.0
    assert M.mean([]) is None


@pytest.fixture
def reg(db, stack, settings):
    svc, store, r = stack
    doc = svc.ingest(db, "p.txt", TXT)
    return build_registry(ToolContext(db, store, r, svc, MockLLM(), settings)), doc


def test_registry_lists_schemas(reg):
    names = {t["name"] for t in reg[0].list_tools()}
    assert {"search_documents", "get_document_metadata", "retrieve_document_section", "compare_documents",
            "summarize_document", "list_uploaded_documents", "delete_document"} <= names
    assert all("properties" in t["input_schema"] or t["input_schema"] for t in reg[0].list_tools())


def test_tool_validation_and_errors(reg):
    r, doc = reg
    with pytest.raises(ToolError) as e: r.call("search_documents", {"query": "", "top_k": 5})
    assert e.value.code == "invalid_arguments"
    with pytest.raises(ToolError) as e: r.call("search_documents", {"query": "x", "top_k": 999})
    assert e.value.code == "invalid_arguments"
    with pytest.raises(ToolError) as e: r.call("nope", {})
    assert e.value.code == "unknown_tool"
    with pytest.raises(ToolError) as e: r.call("get_document_metadata", {"document_id": "zzz"})
    assert e.value.status == 404


def test_destructive_tool_needs_explicit_permission(reg):
    r, doc = reg
    with pytest.raises(ToolError) as e: r.call("delete_document", {"document_id": doc.id})
    assert e.value.code == "permission_denied"
    assert r.call("list_uploaded_documents", {})["documents"][0]["id"] == doc.id  # still there
    assert r.call("delete_document", {"document_id": doc.id}, allow_destructive=True)["deleted"]


def test_section_and_metadata_tools(reg):
    r, doc = reg
    assert r.call("get_document_metadata", {"document_id": doc.id})["sections"] == ["1. Rules"]
    ps = r.call("retrieve_document_section", {"document_id": doc.id, "section": "rules"})["passages"]
    assert "badges" in ps[0]["text"]
    with pytest.raises(ToolError): r.call("retrieve_document_section", {"document_id": doc.id, "section": "zzz"})


def test_call_log_records_durations(reg):
    r, _ = reg
    r.call("search_documents", {"query": "badges"})
    assert r.call_log[-1]["node"] == "tool:search_documents" and r.call_log[-1]["duration_ms"] >= 0
