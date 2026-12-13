import pytest
from app.services.ingestion_service import DuplicateDocument, IngestionError

POLICY = b"""1. Data Retention
Customer records must be retained for seven years after contract termination.
2. Security Requirements
All employees must complete security awareness training annually. Encryption at rest is mandatory.
"""
TRAVEL = b"""1. Travel Policy
Employees may book economy flights only. Hotel stays are capped at 200 dollars per night.
"""


def test_ingest_persists_metadata(db, stack):
    svc, store, _ = stack
    doc = svc.ingest(db, "policy.txt", POLICY)
    assert doc.status == "ready" and doc.chunk_count == len(store.chunks) > 0
    assert all(c["document_id"] == doc.id and c["document_name"] == "policy.txt" and c["page"] == 1
               for c in store.chunks)
    assert "1. Data Retention" in doc.sections


def test_duplicate_detection(db, stack):
    svc, *_ = stack
    d = svc.ingest(db, "a.txt", POLICY)
    with pytest.raises(DuplicateDocument) as e:
        svc.ingest(db, "renamed.txt", POLICY)
    assert e.value.existing_id == d.id


@pytest.mark.parametrize("name,data", [("x.exe", b"abc"), ("e.txt", b"")])
def test_validation(db, stack, name, data):
    with pytest.raises(IngestionError):
        stack[0].ingest(db, name, data)


def test_size_limit(db, stack):
    svc, *_ = stack
    svc.s.max_upload_mb = 0
    with pytest.raises(IngestionError, match="exceeds"):
        svc.ingest(db, "a.txt", b"x")


def test_hybrid_retrieval_and_keyword(db, stack):
    svc, _, r = stack
    p, t = svc.ingest(db, "policy.txt", POLICY), svc.ingest(db, "travel.txt", TRAVEL)
    hits = r.search("how long must customer records be retained", top_k=3)
    assert hits[0].chunk["document_id"] == p.id
    kw = r.keyword("hotel", 3)
    assert kw and kw[0][0]["document_id"] == t.id
    assert r.search("encryption", 3)[0].keyword_score > 0


def test_metadata_filter(db, stack):
    svc, _, r = stack
    svc.ingest(db, "policy.txt", POLICY); t = svc.ingest(db, "travel.txt", TRAVEL)
    hits = r.search("policy requirements", top_k=5, filters={"document_id": t.id})
    assert hits and all(h.chunk["document_id"] == t.id for h in hits)


def test_delete_removes_vectors_and_file(db, stack):
    svc, store, r = stack
    d = svc.ingest(db, "policy.txt", POLICY)
    assert svc.delete(db, d.id) and not store.chunks and not r.search("retained", 3)
    assert not svc.delete(db, d.id)


def test_reindex_and_persistence(db, stack, settings):
    svc, store, _ = stack
    d = svc.ingest(db, "policy.txt", POLICY); n = len(store.chunks)
    svc.reindex(db, d.id)
    assert len(store.chunks) == n
    from app.rag.vector_store import VectorStore
    assert len(VectorStore(store.dim, settings.vector_store_path).chunks) == n
