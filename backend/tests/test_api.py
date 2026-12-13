import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.main import create_app
from app.rag.embeddings import HashEmbedder
from app.rag.llm import MockLLM

VENDOR = b"""VENDOR AGREEMENT

1. Data Breach
The Vendor must notify the Client within 72 hours of discovering a security incident.

2. Payment
The Client shall pay invoices within 30 days of receipt. The Client must not withhold undisputed amounts.
"""
POLICY = b"""SECURITY POLICY

1. Incident Response
Security incidents must be reported within 24 hours of discovery.
"""


@pytest.fixture
def client(settings):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    app = create_app(settings, llm=MockLLM(), embedder=HashEmbedder(), engine=eng)
    c = TestClient(app)
    tok = c.post("/api/auth/register", json={"email": "a@corp.com", "password": "password123"}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    return c


def upload(c, name, data):
    return c.post("/api/documents/upload", files={"file": (name, data, "text/plain")})


def test_auth_required_and_login(client):
    anon = TestClient(client.app)
    assert anon.get("/api/documents").status_code == 401
    assert anon.get("/api/health").json()["llm_mode"] == "mock"
    assert anon.post("/api/auth/login", json={"email": "a@corp.com", "password": "wrongpass1"}).status_code == 401
    assert anon.post("/api/auth/login", json={"email": "a@corp.com", "password": "password123"}).status_code == 200
    assert anon.get("/api/documents", headers={"Authorization": "Bearer junk.token"}).status_code == 401
    assert anon.post("/api/auth/register", json={"email": "bad", "password": "password123"}).status_code == 422


def test_upload_validation(client):
    assert upload(client, "a.exe", b"x").status_code == 415
    assert upload(client, "e.txt", b"").status_code == 400
    client.app.state.ctx.settings.max_upload_mb = 0
    assert upload(client, "big.txt", b"xx").status_code == 413


def test_upload_list_filter_duplicate_delete(client):
    d = upload(client, "vendor.txt", VENDOR)
    assert d.status_code == 201 and d.json()["status"] == "ready" and d.json()["chunk_count"] > 0
    dup = upload(client, "copy.txt", VENDOR)
    assert dup.status_code == 409 and dup.json()["detail"]["existing_id"] == d.json()["id"]
    upload(client, "policy.txt", POLICY)
    assert len(client.get("/api/documents").json()) == 2
    assert [x["filename"] for x in client.get("/api/documents?search=pol").json()] == ["policy.txt"]
    did = d.json()["id"]
    assert client.get(f"/api/documents/{did}").json()["filename"] == "vendor.txt"
    assert client.post(f"/api/documents/{did}/reindex").status_code == 200
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert client.get(f"/api/documents/{did}").status_code == 404
    assert client.delete(f"/api/documents/{did}").status_code == 404
    assert all(c["document_id"] != did for c in client.app.state.ctx.store.chunks)


def test_chat_citations_persistence_and_followup(client):
    did = upload(client, "vendor.txt", VENDOR).json()["id"]
    r = client.post("/api/chat", json={"message": "Within how many hours must the vendor notify the client?"}).json()
    assert r["status"] == "answered" and "72 hours" in r["answer"]
    assert r["citations"][0]["document_id"] == did and r["citations"][0]["page"] == 1
    f = client.post("/api/chat", json={"message": "Why is that needed?", "conversation_id": r["conversation_id"]})
    assert f.status_code == 200 and f.json()["conversation_id"] == r["conversation_id"]
    conv = client.get(f"/api/conversations/{r['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    assert len(client.get("/api/conversations").json()) == 1
    assert client.post("/api/chat", json={"message": "x", "conversation_id": "nope"}).status_code == 404
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_chat_with_no_documents_declines(client):
    r = client.post("/api/chat", json={"message": "What is the notice period?"}).json()
    assert r["status"] in {"fallback", "no_answer"} and r["citations"] == []


def test_document_filter_scopes_retrieval(client):
    upload(client, "vendor.txt", VENDOR); p = upload(client, "policy.txt", POLICY).json()["id"]
    r = client.post("/api/chat", json={"message": "How quickly must incidents be reported?", "document_ids": [p]}).json()
    assert r["status"] == "answered" and {c["document_id"] for c in r["citations"]} == {p}


def test_stream_emits_stages_then_final(client):
    upload(client, "vendor.txt", VENDOR)
    with client.stream("POST", "/api/chat/stream", json={"message": "How many days to pay invoices?"}) as resp:
        events = [json.loads(l[6:]) for l in resp.iter_lines() if l.startswith("data: ")]
    assert [e["step"]["node"] for e in events if e["type"] == "stage"][:3] == ["query_understanding", "planning", "retrieval"]
    assert events[-1]["type"] == "final" and events[-1]["result"]["status"] == "answered"


def test_trace_monitoring_and_stats(client):
    upload(client, "vendor.txt", VENDOR)
    r = client.post("/api/chat", json={"message": "How many days to pay invoices?"}).json()
    t = client.get(f"/api/traces/{r['trace_id']}").json()
    nodes = [s["node"] for s in t["steps"]]
    assert {"query_understanding", "retrieval", "relevance_evaluation", "answer_generation",
            "hallucination_verification", "response", "tool:search_documents"} <= set(nodes)
    assert all({"status", "duration_ms"} <= s.keys() for s in t["steps"])
    st = client.get("/api/stats").json()
    assert st["documents_ready"] == 1 and st["queries_total"] == 1 and st["queries_by_status"] == {"answered": 1}
    assert client.get("/api/traces").json()[0]["id"] == r["trace_id"]
    assert client.get("/api/traces/missing").status_code == 404


def test_summarize_requirements_compare(client):
    a = upload(client, "vendor.txt", VENDOR).json()["id"]; b = upload(client, "policy.txt", POLICY).json()["id"]
    s = client.post(f"/api/documents/{a}/summarize").json()
    assert s["summary"] and s["pages_covered"] == [1] and s["sampled"] is False
    items = client.post(f"/api/documents/{a}/requirements").json()["items"]
    kinds = {i["type"] for i in items}
    assert {"deadline", "prohibition"} <= kinds
    assert any(i["deadline"] == "within 72 hours" for i in items) and all(i["page"] == 1 for i in items)
    cmp = client.post("/api/documents/compare", json={"document_ids": [a, b]}).json()
    assert len(cmp["documents"]) == 2 and set(cmp["differences"]) == {"vendor.txt", "policy.txt"}
    assert client.post("/api/documents/compare", json={"document_ids": [a]}).status_code == 422
    assert client.post("/api/documents/compare", json={"document_ids": [a, "zzz"]}).status_code == 404
    assert client.post("/api/documents/nope/summarize").status_code == 404


def test_evaluation_endpoint_persists(client):
    r = client.post("/api/evaluations/run").json()
    assert r["metrics"]["num_cases"] == 14 and 0 <= r["metrics"]["mrr"] <= 1
    assert len(client.get("/api/evaluations").json()) == 1
