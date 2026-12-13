# Enterprise Document Intelligence & Agentic RAG

An enterprise document assistant. Users upload PDF, DOCX and TXT files; a LangGraph agent workflow retrieves, answers with
page-level citations, and **verifies its own answer against the sources before returning it**. If the documents don't support
an answer, the system says so instead of guessing.

## Project status (read this first)

| Area | State |
|---|---|
| Backend (FastAPI, ingestion, hybrid retrieval, agents, tools, auth, persistence) | Implemented. **49 pytest tests pass.** |
| Frontend (React + TypeScript + Tailwind, 6 pages + login) | Implemented. Type-checks and builds. The API client is exercised end-to-end by `npm run e2e` (20 checks, incl. SSE streaming). **Pages were not visually inspected in a browser.** |
| Real OpenAI path (chat + embeddings) | Written, **never run** (no API key was available during development). |
| PostgreSQL, Docker, Docker Compose | Written, **not run** (neither was available in the build sandbox). Development and all tests use SQLite. Compose YAML parses. |
| MCP | The tool layer is *MCP-style* (named tools, Pydantic JSON schemas). **It is not an MCP server** and makes no protocol-compliance claim. |

Out of the box, with no API key, the app runs in **mock mode**: embeddings are lexical hashes and the "LLM" is a deterministic
rule-based extractor. This makes tests and demos reproducible, but it is not a language model. The UI shows a banner while in mock mode.

## Architecture

```mermaid
flowchart LR
  UI[React dashboard] -->|REST + SSE| API[FastAPI]
  API --> ING[Ingestion service]
  API --> AG[LangGraph agent runner]
  API --> TOOLS[Tool registry]
  ING -->|parse, chunk, embed| VS[(FAISS index + chunk metadata)]
  ING --> PG[(PostgreSQL / SQLite)]
  AG -->|search_documents via registry| TOOLS
  TOOLS --> RET[Hybrid retriever: FAISS + BM25, RRF]
  RET --> VS
  AG --> LLM[OpenAI or MockLLM]
  API --> PG
```

### Agent workflow (LangGraph)

```mermaid
flowchart TD
  U[understand: intent, rewrite, keywords] --> P[plan: subquestions]
  P --> R[retrieve]
  R --> E{evaluate relevance}
  E -- sufficient --> G[generate with citations]
  E -- insufficient, retries left --> R
  E -- insufficient, retries exhausted --> F[fallback]
  G -->|INSUFFICIENT_INFORMATION| X[respond]
  G --> V{verify claims}
  V -- grounded --> X
  V -- unsupported, regeneration left --> G
  V -- unsupported, none left --> F
  F --> X
```

Any node error routes to `fallback`. Limits: 2 retrieval retries, 1 regeneration, graph recursion limit 30 (all configurable).
Each node is a separate module in `backend/app/agents/`; shared state is a typed dict (`state.py`).

### Data flow

1. **Upload** → validate extension, size, emptiness → SHA-256 duplicate check → stored under a server-generated filename.
2. **Parse** (pypdf / python-docx / text) → **clean** → **section-aligned chunking** (a chunk never spans two headings).
3. Every chunk keeps `document_id, document_name, page, section, file_type, uploaded_at`. DOCX has no fixed pages, so ~3,000-character pseudo-pages are used.
4. **Embed** (OpenAI, or hash embedder in mock mode) → FAISS index, persisted to `VECTOR_STORE_PATH`.
5. **Query** → agent graph → answer + citations + trace, persisted to PostgreSQL.

## Reliability design

- **Retrieval gate:** answers are only attempted when retrieved passages cover enough of the question's terms (`RELEVANCE_THRESHOLD`), then an LLM sufficiency check. Otherwise retry with a wider strategy, then decline.
- **Citation validation (code, not LLM):** only `[n]` markers pointing at a real retrieved passage survive. Invented indices are stripped; a claim without a valid citation counts as unsupported.
- **Groundedness:** each sentence is checked against its cited passages. Any number in a claim must literally appear in the cited text. This hard rule overrides the LLM verdict. Below `GROUNDEDNESS_THRESHOLD` → one regeneration → fallback.
- **Fallbacks are explicit.** A declined answer carries no citations. Closest passages may be shown, clearly labelled *unverified*.
- **Prompt injection:** document text is untrusted data. Passages are HTML-escaped inside delimited blocks so they can't close the delimiter; the planner sees only the user's question (never retrieved text) and can only choose from an allowlist; the destructive `delete_document` tool is refused unless called by the authenticated DELETE endpoint. *Caveat:* tests prove the escaping and permission logic; they cannot prove that a given real LLM ignores injected instructions.

## MCP-style tools

`backend/app/tools/` — each tool has a name, description, Pydantic input and output model, and is callable independently. `registry.list_tools()` returns JSON schemas so a real MCP server could wrap the registry later.

`search_documents`, `get_document_metadata`, `retrieve_document_section`, `compare_documents`, `summarize_document`, `list_uploaded_documents`, `delete_document` (destructive, gated), plus `extract_requirements` (deterministic pattern extraction: every item is a verbatim sentence with page and section).

## Quick start (local, mock mode)

```bash
# backend (Python 3.11+)
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env          # edit as needed; set OPENAI_API_KEY for real generation
mkdir -p data
uvicorn app.main:app_factory --factory --reload --port 8000     # Swagger UI: http://localhost:8000/docs

# frontend (Node 20+), in a second terminal
cd frontend && npm install && npm run dev                          # http://localhost:5173
```

Open the app, create an account, upload files from `data/sample_documents/`, and ask e.g. *"How long does the vendor have to notify the client of a security incident?"*

## Docker (untested in the build environment; please report issues)

```bash
cp .env.example .env     # set SECRET_KEY (openssl rand -hex 32), POSTGRES_PASSWORD, optionally OPENAI_API_KEY
docker compose up --build
# UI: http://localhost:8080   API docs: http://localhost:8000/docs
```

Services: `db` (PostgreSQL 16), `backend` (single uvicorn worker), `frontend` (nginx, proxies `/api` with buffering off for SSE).

## Configuration

All settings are environment variables (see `.env.example`): `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, `OPENAI_EMBEDDING_MODEL`,
`DATABASE_URL`, `VECTOR_STORE_PATH`, `UPLOAD_DIRECTORY`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `TOP_K`, plus thresholds, `MAX_UPLOAD_MB`,
`SECRET_KEY`, `TOKEN_TTL_MINUTES`, `ALLOW_REGISTRATION`, `CORS_ORIGINS`. API keys are read from the environment only, never stored in the database, and log output is redacted.
**Changing the embedding model requires re-indexing** (vector dimensions differ): delete and re-upload documents.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Create account / sign in (bearer token) |
| GET | `/api/auth/me` | Current user |
| POST | `/api/documents/upload` | Upload (415 bad type, 413 too large, 409 duplicate) |
| GET | `/api/documents?search=&status=&file_type=` | List and filter |
| GET / DELETE | `/api/documents/{id}` | Detail / delete (removes file, vectors, row) |
| POST | `/api/documents/{id}/reindex` | Re-chunk and re-embed |
| POST | `/api/documents/{id}/summarize` | Summary + key points |
| POST | `/api/documents/{id}/requirements` | Obligations, prohibitions, deadlines |
| POST | `/api/documents/compare` | Compare 2–5 documents |
| POST | `/api/chat` | Question → answer, citations, trace id |
| POST | `/api/chat/stream` | Same, as server-sent events (one event per agent stage, then the result) |
| GET | `/api/conversations`, `/api/conversations/{id}` | History |
| GET | `/api/stats`, `/api/traces`, `/api/traces/{id}` | Dashboard and agent monitor data |
| GET / POST | `/api/evaluations`, `/api/evaluations/run` | Evaluation history / run |
| GET | `/api/health` | Status, vector count, llm/embedding mode |

*Streaming note:* the stream reports **agent stages in real time**; the answer text itself arrives as a single final event (it must be verified before release), not token-by-token.
Documents are a shared workspace for all authenticated users; conversations are per user.

## Database

`users`, `documents` (status, counts, section list, content hash), `conversations`, `messages` (citations as JSON), `query_logs`
(status, retrieval confidence, groundedness, duration), `agent_traces` (per-step status/duration/details, retry count, fallback flag),
`evaluation_results`. SQLAlchemy ORM throughout (no string-built SQL). Tables are created at startup; there is no migration tool yet.

## Evaluation

```bash
cd backend && python -m app.evaluation.runner      # or the Evaluation page / POST /api/evaluations/run
```

14 questions (12 answerable incl. one multi-document, 2 unanswerable) over 3 sample documents, run on an isolated in-memory index.
Chunk relevance = chunk from a listed document containing an evidence snippet. Metrics: Precision@5, Recall@5, MRR, Hit rate@5,
answer correctness, citation accuracy, faithfulness, unanswerable handling.

Latest run (**mock LLM + hash embeddings**): Precision@5 0.22, Recall@5 1.0, MRR 1.0, Hit rate@5 1.0, answer correctness 1.0,
citation accuracy 1.0, faithfulness 1.0, unanswerable handling 1.0.

**How to read these numbers:** they confirm the pipeline is wired correctly and regressions are caught. They are *not* evidence of real-world quality: the corpus is tiny, the questions reuse the documents' own wording, and mock mode is lexical. Precision@5 cannot exceed 0.2 because each question has one relevant chunk. Faithfulness uses the system's own verifier, so it is partly circular. Run with a real key and your own documents/questions (edit `data/sample_documents/eval_dataset.json`) for meaningful figures.
The evaluation also found a real defect (a relevance gate that rejected inflected words like "reporting" vs "reported"), fixed with light stemming.

## Testing

```bash
cd backend && pytest -q                 # 49 tests, no network or paid API calls (mock LLM, hash embeddings, in-memory SQLite)
cd frontend && npm run build            # type-check + production build
cd backend && uvicorn app.main:app_factory --factory --port 8000 &   # then, with `npm run dev` running:
cd frontend && npm run e2e              # drives the real frontend API client through the Vite proxy
```

Covered: parsing (PDF/DOCX/TXT, corrupt files), chunking and metadata, retrieval (semantic, keyword, hybrid, filters), duplicate detection, retry-after-failure, agent graph (retries, limits, fallback, hallucinated figures, invalid citations, follow-ups, injection escaping, node errors), tools (validation, permissions), API (auth, uploads, chat, streaming, traces, summaries, comparison, evaluation), metric math, log redaction.

## Observability

Structured JSON logs (`app/core/logging.py`) for queries, agent steps, tool calls, retries, errors and durations, with API-key patterns redacted. Every run persists a trace; the Agent monitor page shows the stage timeline, retrieval attempts, tool calls, retry/fallback events and per-step details.

## Known limitations

- **Single process:** the FAISS index and BM25 cache are in memory (persisted to disk). Run one backend worker; scaling out needs an external vector store.
- **Exact (flat) FAISS search** — fine for thousands of chunks, not millions.
- **No reranker** beyond reciprocal-rank fusion.
- **Summaries of long documents sample 12 passages** (flagged in the API and UI) rather than map-reduce over everything.
- **Scanned/image PDFs have no text** and fail ingestion (no OCR).
- **Relevance gate is lexical** (term overlap with light stemming); with real embeddings it should also use semantic score.
- **No migrations, rate limiting or password reset;** registration is open unless `ALLOW_REGISTRATION=false`.
- Chat answers are produced in one piece after verification; only agent stages stream.
- Mock mode and the first-party tests cannot show how a real LLM behaves; verify with your own documents.
