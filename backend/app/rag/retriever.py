from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from app.rag.embeddings import Embedder, tokenize
from app.rag.vector_store import VectorStore

RRF_K = 60


class LuceneBM25(BM25Okapi):
    """BM25Okapi variant with Lucene IDF, log(1 + (N-n+0.5)/(n+0.5)).

    The stock IDF is 0 for terms present in half the corpus (and negative above that),
    which silently disables keyword search on small corpora.
    """

    def _calc_idf(self, nd):
        import math
        self.idf = {w: math.log(1 + (self.corpus_size - n + 0.5) / (n + 0.5)) for w, n in nd.items()}
        self.average_idf = sum(self.idf.values()) / len(self.idf) if self.idf else 0.0


@dataclass
class Hit:
    chunk: dict
    score: float           # fused RRF score (ranking)
    semantic_score: float  # raw cosine similarity (confidence signal); 0 if not in semantic results
    keyword_score: float   # raw BM25 score; 0 if no keyword match


class HybridRetriever:
    def __init__(self, store: VectorStore, embedder: Embedder):
        self.store, self.embedder = store, embedder
        self._bm25_cache: tuple[int, BM25Okapi | None] = (-1, None)

    def _bm25(self) -> BM25Okapi | None:  # callers hold store.lock
        if self._bm25_cache[0] != self.store.version:
            corpus = [tokenize(c["text"]) for c in self.store.chunks]
            self._bm25_cache = (self.store.version, LuceneBM25(corpus) if corpus else None)
        return self._bm25_cache[1]

    def semantic(self, query: str, top_k: int, filters: dict | None = None):
        return self.store.search(self.embedder.embed([query])[0], top_k, filters)

    def keyword(self, query: str, top_k: int, filters: dict | None = None):
        with self.store.lock:
            return self._keyword(query, top_k, filters)

    def _keyword(self, query: str, top_k: int, filters: dict | None = None):
        bm25 = self._bm25()
        toks = tokenize(query)
        if bm25 is None or not toks:
            return []
        scores = bm25.get_scores(toks)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        out = [(self.store.chunks[i], float(scores[i])) for i in ranked
               if scores[i] > 0 and self.store.matches(self.store.chunks[i], filters)]
        return out[:top_k]

    def search(self, query: str, top_k: int = 5, filters: dict | None = None, pool: int = 20) -> list[Hit]:
        sem, kw = self.semantic(query, pool, filters), self.keyword(query, pool, filters)
        fused: dict[str, Hit] = {}
        for rank, (c, s) in enumerate(sem):
            h = fused.setdefault(c["chunk_id"], Hit(c, 0.0, 0.0, 0.0))
            h.score += 1 / (RRF_K + rank + 1); h.semantic_score = s
        for rank, (c, s) in enumerate(kw):
            h = fused.setdefault(c["chunk_id"], Hit(c, 0.0, 0.0, 0.0))
            h.score += 1 / (RRF_K + rank + 1); h.keyword_score = s
        return sorted(fused.values(), key=lambda h: h.score, reverse=True)[:top_k]
