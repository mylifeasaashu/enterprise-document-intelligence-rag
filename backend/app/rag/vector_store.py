import json
import threading
from functools import wraps
from pathlib import Path

import faiss
import numpy as np


def _locked(fn):
    @wraps(fn)
    def w(self, *a, **k):
        with self.lock:
            return fn(self, *a, **k)
    return w


class VectorStore:
    """FAISS inner-product index (cosine on normalized vectors) + chunk metadata, persisted to disk."""

    def __init__(self, dim: int, path: str | None = None):
        self.dim, self.path = dim, Path(path) if path else None
        self.chunks: list[dict] = []
        self.vectors = np.zeros((0, dim), dtype="float32")
        self.version = 0
        self.lock = threading.RLock()
        self._rebuild()
        if self.path and (self.path / "chunks.json").exists():
            self.load()

    def _rebuild(self):
        self.index = faiss.IndexFlatIP(self.dim)
        if len(self.vectors):
            self.index.add(self.vectors)
        self.version += 1

    @_locked
    def add(self, chunks: list[dict], vectors: np.ndarray):
        assert len(chunks) == len(vectors) and vectors.shape[1] == self.dim
        self.chunks.extend(chunks)
        self.vectors = np.vstack([self.vectors, vectors.astype("float32")])
        self.index.add(vectors.astype("float32")); self.version += 1
        self.save()

    @_locked
    def delete_document(self, document_id: str) -> int:
        keep = [i for i, c in enumerate(self.chunks) if c["document_id"] != document_id]
        removed = len(self.chunks) - len(keep)
        if removed:
            self.chunks = [self.chunks[i] for i in keep]
            self.vectors = self.vectors[keep] if keep else np.zeros((0, self.dim), dtype="float32")
            self._rebuild(); self.save()
        return removed

    @staticmethod
    def matches(chunk: dict, filters: dict | None) -> bool:
        if not filters:
            return True
        for k, v in filters.items():
            allowed = v if isinstance(v, (list, tuple, set)) else [v]
            if chunk.get(k) not in allowed:
                return False
        return True

    @_locked
    def search(self, qvec: np.ndarray, k: int, filters: dict | None = None) -> list[tuple[dict, float]]:
        if not self.chunks:
            return []
        n = len(self.chunks) if filters else min(len(self.chunks), k)
        scores, idx = self.index.search(qvec.reshape(1, -1).astype("float32"), n)
        hits = [(self.chunks[i], float(s)) for s, i in zip(scores[0], idx[0])
                if i != -1 and self.matches(self.chunks[i], filters)]
        return hits[:k]

    def save(self):
        if not self.path:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        np.save(self.path / "vectors.npy", self.vectors)
        (self.path / "chunks.json").write_text(json.dumps(self.chunks))

    def load(self):
        self.chunks = json.loads((self.path / "chunks.json").read_text())
        self.vectors = np.load(self.path / "vectors.npy")
        self._rebuild()
