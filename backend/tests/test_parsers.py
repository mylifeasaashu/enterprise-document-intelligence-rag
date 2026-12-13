import io
import pytest
from docx import Document as Docx

from app.ingestion.parsers import parse_docx, parse_pdf
from app.rag.text_utils import content_tokens, coverage


def make_pdf(pages: list[str]) -> bytes:
    """Build a minimal valid multi-page text PDF (no external PDF library needed)."""
    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, t in enumerate(pages):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")
        stream = f"BT /F1 12 Tf 50 700 Td ({t}) Tj ET"
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()


def make_docx() -> bytes:
    d = Docx()
    d.add_heading("Termination", level=1); d.add_paragraph("Either party may terminate with 60 days notice.")
    d.add_heading("Payment", level=1); d.add_paragraph("Invoices are due within 30 days.")
    buf = io.BytesIO(); d.save(buf); return buf.getvalue()


def test_pdf_pages_and_text():
    pages = parse_pdf(make_pdf(["Alpha clause on page one", "Beta clause on page two"]))
    assert [p for p, _ in pages] == [1, 2]
    assert "Alpha" in pages[0][1] and "Beta" in pages[1][1]


def test_docx_headings_preserved():
    text = "\n".join(t for _, t in parse_docx(make_docx()))
    assert "# Termination" in text and "60 days" in text


def test_pdf_ingestion_keeps_page_numbers(db, stack):
    svc, store, r = stack
    doc = svc.ingest(db, "contract.pdf", make_pdf(["Liability is capped at 500000 dollars", "Governing law is Delaware"]))
    assert doc.status == "ready" and doc.page_count == 2
    hit = r.search("governing law", 1)[0].chunk
    assert hit["page"] == 2 and hit["file_type"] == "pdf"


def test_docx_ingestion_sections(db, stack):
    svc, *_ = stack
    doc = svc.ingest(db, "terms.docx", make_docx())
    assert doc.status == "ready" and set(doc.sections) == {"Termination", "Payment"}


def test_corrupt_files_fail_cleanly(db, stack):
    svc, store, _ = stack
    for name, data in (("bad.pdf", b"not a pdf"), ("bad.docx", b"not a docx")):
        d = svc.ingest(db, name, data)
        assert d.status == "failed" and d.error
    assert not store.chunks  # nothing half-indexed


def test_stemming_matches_inflections():
    assert content_tokens("reporting reported reports") == ["report"] * 3
    assert coverage(content_tokens("incident reporting deadlines"), "incidents must be reported") == pytest.approx(2 / 3)
    assert content_tokens("business") == ["business"]  # 'ss' endings untouched


def test_failed_document_can_be_retried(db, stack):
    svc, store, r = stack
    real, calls = svc.embedder, {"n": 0}

    class FlakyOnce:
        dim = real.dim
        def embed(self, texts):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("embedding service unavailable")
            return real.embed(texts)

    svc.embedder = FlakyOnce()
    first = svc.ingest(db, "a.txt", b"Retention is seven years.")
    assert first.status == "failed" and not store.chunks
    second = svc.ingest(db, "a.txt", b"Retention is seven years.")  # same bytes: replaces the failed record
    assert second.status == "ready" and second.id != first.id and store.chunks
    from app.models.orm import Document
    assert db.query(Document).count() == 1
