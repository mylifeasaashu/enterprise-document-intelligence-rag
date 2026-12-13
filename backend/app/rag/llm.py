"""LLM abstraction. `payload` carries structured inputs for the rule-based MockLLM; real LLMs use the prompts."""
import json
import re
from typing import Protocol

from app.rag.text_utils import content_tokens, coverage, split_sentences

NOT_FOUND = "INSUFFICIENT_INFORMATION"
JSON_TASKS = {"understand", "plan", "evaluate", "verify", "summarize", "compare"}


class LLM(Protocol):
    def complete(self, task: str, system: str, user: str, payload: dict | None = None) -> str: ...


def parse_json(raw: str) -> dict | None:
    try:
        m = re.search(r"\{.*\}", raw, re.S)
        return json.loads(m.group(0)) if m else None
    except (json.JSONDecodeError, TypeError):
        return None


class OpenAILLM:
    def __init__(self, model: str, api_key: str):
        from openai import OpenAI
        self.client, self.model = OpenAI(api_key=api_key), model

    def complete(self, task, system, user, payload=None) -> str:
        kw = {"response_format": {"type": "json_object"}} if task in JSON_TASKS else {}
        r = self.client.chat.completions.create(
            model=self.model, temperature=0, **kw,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        return r.choices[0].message.content or ""


class MockLLM:
    """Deterministic, rule-based stand-in for tests/offline demos. It is NOT a language model."""
    FOLLOWUP = {"it", "its", "that", "this", "they", "them", "those", "these"}

    def complete(self, task, system, user, payload=None) -> str:
        p = payload or {}
        return getattr(self, f"_{task}")(p)

    def _understand(self, p):
        q, hist = p["query"], p.get("history", [])
        last_user = next((m["content"] for m in reversed(hist) if m["role"] == "user"), None)
        rewritten = q
        if last_user and set(re.findall(r"\w+", q.lower())) & self.FOLLOWUP:
            rewritten = f"{q} (regarding: {last_user})"
        low = q.lower()
        intent = ("summarize" if "summar" in low else "compare" if "compar" in low else
                  "extract" if re.search(r"requirement|obligation|deadline|clause", low) else "qa")
        kws = content_tokens(rewritten)
        return json.dumps({"intent": intent, "rewritten_query": rewritten, "keywords": kws,
                           "entities": [w for w in re.findall(r"\b[A-Z][a-zA-Z]+\b", q)[1:]]})

    def _plan(self, p):
        return json.dumps({"subquestions": [p["query"]], "tools": ["search_documents"]})

    def _evaluate(self, p):
        return json.dumps({"sufficient": p["coverage"] >= 0.5, "reason": "lexical coverage"})

    def _answer(self, p):
        qt = content_tokens(p["query"]); scored = []
        for i, text in enumerate(p["passages"], 1):
            for s in split_sentences(text):
                scored.append((coverage(qt, s), i, s))
        scored.sort(key=lambda x: -x[0])
        best = [x for x in scored[:2] if x[0] >= 0.34]
        if not best:
            return NOT_FOUND
        return " ".join(f"{s.rstrip('.')}. [{i}]" for _, i, s in best)

    def _verify(self, p):
        out = []
        for i, c in enumerate(p["claims"]):
            out.append({"i": i, "supported": coverage(content_tokens(c["claim"]), c["evidence"]) >= 0.5})
        return json.dumps({"claims": out})

    def _summarize(self, p):
        sents = [split_sentences(t)[0] for t in p["passages"] if split_sentences(t)]
        return json.dumps({"summary": " ".join(sents[:4]), "key_points": sents[:8]})

    def _compare(self, p):
        toks = {n: set(content_tokens(t)) for n, t in p["docs"].items()}
        shared = set.intersection(*toks.values()) if toks else set()
        return json.dumps({"similarities": sorted(shared)[:10],
                           "differences": {n: sorted(t - shared)[:10] for n, t in toks.items()}})
