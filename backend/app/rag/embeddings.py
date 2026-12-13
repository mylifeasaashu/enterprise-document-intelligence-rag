import hashlib
import re
from typing import Protocol

import numpy as np

from app.core.config import get_settings


def tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


class Embedder(Protocol):
    dim: int
    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashEmbedder:
    """Deterministic lexical-hash embeddings. For tests/offline use only; not semantic."""
    def __init__(self, dim: int = 384):
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype="float32")
        for i, t in enumerate(texts):
            for tok in tokenize(t):
                h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:8], "big")
                out[i, h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)


class OpenAIEmbedder:
    dim = 1536

    def __init__(self, model: str, api_key: str):
        from openai import OpenAI
        self.client, self.model = OpenAI(api_key=api_key), model
        if "large" in model:
            self.dim = 3072

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = []
        for i in range(0, len(texts), 96):
            resp = self.client.embeddings.create(model=self.model, input=texts[i:i + 96])
            vecs.extend(d.embedding for d in resp.data)
        arr = np.array(vecs, dtype="float32")
        return arr / np.linalg.norm(arr, axis=1, keepdims=True)


def get_embedder() -> Embedder:
    s = get_settings()
    if s.openai_api_key:
        return OpenAIEmbedder(s.openai_embedding_model, s.openai_api_key)
    return HashEmbedder()
