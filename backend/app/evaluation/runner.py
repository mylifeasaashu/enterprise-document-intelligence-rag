"""Reproducible evaluation over the bundled sample documents, using an isolated in-memory index."""
import json
import tempfile
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.graph import AgentRunner
from app.agents.state import AgentDeps
from app.core.config import Settings
from app.database.base import Base
from app.evaluation import metrics as M
from app.models import orm  # noqa: F401
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import VectorStore
from app.services.ingestion_service import IngestionService

K = 5


def run_evaluation(settings: Settings, llm, embedder, k: int = K, docs_dir: str | None = None) -> dict:
    docs_dir = Path(docs_dir or settings.sample_documents_dir)
    dataset = json.loads((docs_dir / "eval_dataset.json").read_text())["cases"]
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    db = sessionmaker(bind=eng, expire_on_commit=False)()
    with tempfile.TemporaryDirectory() as tmp:
        s = settings.model_copy(update={"upload_directory": tmp, "vector_store_path": ""})
        store = VectorStore(embedder.dim, None)  # in-memory, never touches the real index
        svc = IngestionService(s, store, embedder)
        ids = {}
        for p in sorted(docs_dir.glob("*.txt")):
            ids[p.name] = svc.ingest(db, p.name, p.read_bytes()).id
        retriever = HybridRetriever(store, embedder)
        runner = AgentRunner(AgentDeps(llm, retriever.search, s))
        by_id = {v: n for n, v in ids.items()}

        def relevant(chunk: dict, case: dict) -> bool:
            return (by_id.get(chunk["document_id"]) in case["relevant_documents"]
                    and any(e.lower() in chunk["text"].lower() for e in case["evidence"]))

        P, R, RR, HIT, CITE, FAITH, CORRECT, UNANS, cases = [], [], [], [], [], [], [], [], []
        for c in dataset:
            row = {"id": c["id"], "question": c["question"], "answerable": c["answerable"]}
            out = runner.run(c["question"])
            row.update(status=out["status"], answer=out["answer"], groundedness=out["groundedness"])
            if c["answerable"]:
                flags = [relevant(h.chunk, c) for h in retriever.search(c["question"], k)]
                total = sum(relevant(ch, c) for ch in store.chunks)
                P.append(M.precision_at_k(flags, k)); R.append(M.recall_at_k(flags, total, k))
                RR.append(M.reciprocal_rank(flags)); HIT.append(M.hit_at_k(flags, k))
                ok = out["status"] == "answered"
                CORRECT.append(float(ok and all(x.lower() in out["answer"].lower() for x in c["expected_answer_contains"])))
                if out["citations"]:  # a citation is accurate if the cited chunk really holds evidence
                    by_chunk = {ch["chunk_id"]: ch for ch in store.chunks}
                    CITE.append(sum(relevant(by_chunk[ct["chunk_id"]], c) for ct in out["citations"]) / len(out["citations"]))
                elif ok:
                    CITE.append(0.0)
                if out["groundedness"] is not None and ok:
                    FAITH.append(out["groundedness"])
                row.update(hit=bool(HIT[-1]), correct=bool(CORRECT[-1]))
            else:  # must decline: no answer and no citations
                UNANS.append(float(out["status"] in {"no_answer", "fallback"} and not out["citations"]))
                row.update(declined=bool(UNANS[-1]))
            cases.append(row)
    db.close()
    return {"metrics": {f"precision_at_{k}": M.mean(P), f"recall_at_{k}": M.mean(R), "mrr": M.mean(RR),
                        f"hit_rate_at_{k}": M.mean(HIT), "answer_correctness": M.mean(CORRECT),
                        "citation_accuracy": M.mean(CITE), "faithfulness": M.mean(FAITH),
                        "unanswerable_handling": M.mean(UNANS), "num_cases": len(dataset), "k": k},
            "cases": cases}


if __name__ == "__main__":
    from app.core.config import get_settings
    from app.rag.embeddings import get_embedder
    from app.rag.llm import MockLLM, OpenAILLM
    st = get_settings()
    llm = OpenAILLM(st.openai_chat_model, st.openai_api_key) if st.openai_api_key else MockLLM()
    print(json.dumps(run_evaluation(st, llm, get_embedder()), indent=2))
