import hashlib
import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.ingestion.chunking import chunk_pages
from app.ingestion.parsers import UnsupportedFileType, parse_document
from app.models.orm import Document
from app.rag.embeddings import Embedder
from app.rag.vector_store import VectorStore

log = logging.getLogger("ingestion")


class IngestionError(ValueError):
    pass


class DuplicateDocument(IngestionError):
    def __init__(self, existing_id: str):
        super().__init__(f"Duplicate of existing document {existing_id}")
        self.existing_id = existing_id


class IngestionService:
    def __init__(self, settings: Settings, store: VectorStore, embedder: Embedder):
        self.s, self.store, self.embedder = settings, store, embedder

    def _index(self, doc: Document, pages: list[tuple[int, str]]):
        chunks = chunk_pages(pages, self.s.chunk_size, self.s.chunk_overlap)
        if not chunks:
            raise IngestionError("No extractable text found in document")
        records = [{"chunk_id": f"{doc.id}:{c.chunk_index}", "document_id": doc.id,
                    "document_name": doc.filename, "file_type": doc.file_type, "page": c.page,
                    "section": c.section, "chunk_index": c.chunk_index,
                    "uploaded_at": doc.uploaded_at.isoformat(), "text": c.text} for c in chunks]
        self.store.add(records, self.embedder.embed([r["text"] for r in records]))
        doc.chunk_count, doc.page_count = len(records), max(p for p, _ in pages)
        doc.sections = sorted({c.section for c in chunks if c.section}, key=lambda x: x)

    def ingest(self, db: Session, filename: str, data: bytes, user_id: str | None = None) -> Document:
        ext = Path(filename).suffix.lower()
        if ext not in self.s.allowed_extensions:
            raise IngestionError(f"Unsupported file type: {ext or 'none'}")
        if not data:
            raise IngestionError("File is empty")
        if len(data) > self.s.max_upload_mb * 1024 * 1024:
            raise IngestionError(f"File exceeds {self.s.max_upload_mb} MB limit")
        digest = hashlib.sha256(data).hexdigest()
        if (dup := db.query(Document).filter_by(content_hash=digest).first()):
            if dup.status != "failed":
                raise DuplicateDocument(dup.id)
            self.delete(db, dup.id)  # a failed attempt must not block retrying the same file

        doc = Document(filename=Path(filename).name, file_type=ext.lstrip("."), size_bytes=len(data),
                       content_hash=digest, storage_path="", user_id=user_id)
        db.add(doc); db.flush()
        upload_dir = Path(self.s.upload_directory); upload_dir.mkdir(parents=True, exist_ok=True)
        path = upload_dir / f"{doc.id}{ext}"  # server-generated name: no user-controlled paths
        path.write_bytes(data); doc.storage_path = str(path)
        try:
            self._index(doc, parse_document(filename, data))
            doc.status = "ready"
        except (IngestionError, UnsupportedFileType, Exception) as e:  # parsers raise varied errors
            self.store.delete_document(doc.id)
            doc.status, doc.error = "failed", str(e)[:500]
            log.warning("ingestion_failed", extra={"document_id": doc.id, "error": type(e).__name__})
        db.commit()
        return doc

    def delete(self, db: Session, document_id: str) -> bool:
        doc = db.get(Document, document_id)
        if not doc:
            return False
        self.store.delete_document(document_id)
        Path(doc.storage_path).unlink(missing_ok=True)
        db.delete(doc); db.commit()
        return True

    def reindex(self, db: Session, document_id: str) -> Document:
        doc = db.get(Document, document_id)
        if not doc:
            raise IngestionError("Document not found")
        self.store.delete_document(document_id)
        data = Path(doc.storage_path).read_bytes()
        self._index(doc, parse_document(doc.storage_path, data))
        doc.status, doc.error = "ready", None
        db.commit()
        return doc
