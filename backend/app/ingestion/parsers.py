"""Document parsers. Each returns a list of (page_number, text) tuples."""
from pathlib import Path
import io

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED = {".pdf", ".docx", ".txt"}
DOCX_PAGE_CHARS = 3000  # DOCX has no fixed pages; use pseudo-pages for citations.


class UnsupportedFileType(ValueError):
    pass


def parse_pdf(data: bytes) -> list[tuple[int, str]]:
    reader = PdfReader(io.BytesIO(data))
    return [(i + 1, p.extract_text() or "") for i, p in enumerate(reader.pages)]


def parse_docx(data: bytes) -> list[tuple[int, str]]:
    doc = DocxDocument(io.BytesIO(data))
    pages, buf, page = [], "", 1
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if para.style and para.style.name.startswith("Heading"):
            text = f"# {text}"
        buf += text + "\n"
        if len(buf) >= DOCX_PAGE_CHARS:
            pages.append((page, buf)); buf, page = "", page + 1
    if buf:
        pages.append((page, buf))
    return pages


def parse_txt(data: bytes) -> list[tuple[int, str]]:
    return [(1, data.decode("utf-8", errors="replace"))]


def parse_document(filename: str, data: bytes) -> list[tuple[int, str]]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise UnsupportedFileType(f"Unsupported file type: {ext}")
    return {".pdf": parse_pdf, ".docx": parse_docx, ".txt": parse_txt}[ext](data)
