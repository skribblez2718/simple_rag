# Simple RAG

> **Capstone Project** — Building Generative AI-Powered Applications with Python (IBM)

Local-first, citation-first RAG chat application.

## Architecture

- **Backend**: FastAPI (127.0.0.1:8000) + SQLite (WAL) + Chroma (PersistentClient)
- **Frontend**: Vite + Lit + TypeScript (localhost:5173)
- **LLM**: Ollama (localhost:11434) — ChatOllama for chat, OllamaEmbeddings for embeddings
- **Orchestration**: LangGraph (6-node StateGraph)

## Setup

### Prerequisites

- Python ≥ 3.11
- [Bun](https://bun.sh) ≥ 1.0
- [Ollama](https://ollama.com) running on localhost:11434

### One-time install

```bash
make install            # creates .venv/ and installs all deps
```

### Run — one command starts everything

```bash
make dev                # starts backend (8000) + frontend (5173) in one process
# Open http://localhost:5173
# Ctrl-C stops both
```

If you don't have `make`, invoke the script directly:

```bash
./scripts/dev.sh
```

### One command runs all tests

```bash
make test               # backend unit + integration + frontend vitest + tsc --noEmit
make test-quick         # skip integration tests
./scripts/test.sh       # same, no make required
```

### Other make targets

| Target | What it does |
|--------|-------------|
| `make install` | One-time: create .venv, install backend + frontend deps |
| `make dev` | **Start both servers in one process** (Ctrl-C to stop) |
| `make dev-be` | Start only the backend (foreground) |
| `make dev-fe` | Start only the frontend (foreground) |
| `make check` | Exit 0 if both services respond, 1 otherwise (CI-friendly) |
| `make test` | Run pytest + vitest + tsc |
| `make test-quick` | Run unit tests only (skip integration) |
| `make stop` | Kill any leftover uvicorn/vite processes from this project |
| `make clean` | Remove .run-logs/ and __pycache__ junk |

### Manual two-terminal workflow (advanced)

If you need to run the services in separate terminals (e.g. to attach a debugger to one of them):

```bash
# Terminal 1 — Backend
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend
bun run dev
```

The frontend dev server proxies `/api/*` to `http://localhost:8000`, so the two stay in sync.

### Pull Required Models

```bash
ollama pull nomic-embed-text    # Embedding model (required for ingestion)
ollama pull llama3.1:8b         # Chat model (or any model you prefer)
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/health | Dependency health (Ollama, SQLite, Chroma) |
| GET | /api/models | Proxy Ollama /api/tags (5-min cache) |
| POST | /api/documents | Upload document (PDF/DOCX/XLSX/PPTX/TXT/MD/HTML/CSV, ≤100 MB, auto-triggers ingestion) |
| GET | /api/documents | Paginated document list |
| GET | /api/documents/{id} | Single document |
| DELETE | /api/documents/{id} | Delete document + files + chunks |
| GET | /api/documents/{id}/preview | First 10,000 chars of extracted text (PDFs) |
| POST | /api/documents/{id}/reindex | Trigger reindexing (202 + job_id) |
| POST | /api/conversations | Create conversation |
| GET | /api/conversations | Paginated conversation list |
| GET | /api/conversations/{id} | Conversation with messages + documents |
| PATCH | /api/conversations/{id} | Rename / change model |
| DELETE | /api/conversations/{id} | Delete conversation (cascade) |
| POST | /api/conversations/{id}/documents | Link document to conversation |
| DELETE | /api/conversations/{id}/documents/{did} | Unlink document |
| POST | /api/conversations/{id}/messages/stream | SSE streaming chat |
| GET | /api/settings | Get all settings |
| PATCH | /api/settings | Update settings (partial) |

## SSE Events

The chat streaming endpoint emits events in order:

```
status(loading) → status(retrieving|no_sources) → sources → tokens... → status(done) → [done]
```

On error: `error` event with `{code, message}`.

## Troubleshooting

### Ollama unreachable

- Ensure `ollama serve` is running on localhost:11434
- `/api/health` reports `ollama_reachable: false`
- Chat returns 503 with `OLLAMA_UNREACHABLE` error event
- UI shows a remediation banner

### No embedding model installed

- Run `ollama pull nomic-embed-text`
- Settings page shows available embedding models
- Document ingestion is blocked until one is selected
- Chat-only mode still works

### Chroma initialization failure

- Ensure `data/chroma/` directory is writable
- Check for DuckDB dependency: `pip list | grep duckdb`
- Chroma `PersistentClient` requires DuckDB

## Project Structure

```
simple_rag/
├── app/
│   ├── main.py              # FastAPI app + lifespan
│   ├── api/                  # REST endpoints
│   │   ├── health.py
│   │   ├── documents.py
│   │   ├── conversations.py
│   │   ├── messages.py       # SSE streaming
│   │   └── settings.py
│   ├── core/                 # Error handling, caching
│   │   ├── errors.py
│   │   └── cache.py
│   ├── db/                   # SQLite schema + connection
│   │   ├── schema.py
│   │   └── db.py
│   ├── graph/                # LangGraph workflow
│   │   ├── state.py          # RAGState TypedDict
│   │   ├── nodes.py          # 6 node functions
│   │   └── graph.py          # StateGraph builder
│   ├── loaders/              # Document loaders
│   │   └── pdf.py            # PyPDF text extraction
│   ├── retrievers/           # Chroma MMR retrieval
│   │   └── __init__.py
│   ├── schemas/
│   └── services/             # Business logic
│       ├── citation.py       # Citation normalizer
│       ├── deduplication.py  # SHA-256 dedup + validation
│       ├── ingestion.py      # Ingestion pipeline
│       └── ollama_proxy.py   # Ollama health + model cache
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── vitest.config.ts
│   └── src/
│       ├── main.ts
│       ├── context/
│       │   └── app-context.ts    # @lit/context providers
│       ├── services/
│       │   └── api.ts            # API client + SSE
│       └── components/           # 13 Lit components
│           ├── app-shell.ts
│           ├── theme-provider.ts
│           ├── conversation-list.ts
│           ├── conversation-item.ts
│           ├── chat-thread.ts
│           ├── chat-message.ts
│           ├── chat-composer.ts
│           ├── source-chip.ts
│           ├── source-panel.ts
│           ├── run-state-panel.ts
│           ├── document-list.ts
│           ├── settings-page.ts
│           └── model-picker.ts
├── tests/
│   ├── unit/                 # Python unit tests (21 files)
│   └── integration/          # Python integration tests (11 files)
├── data/                     # Runtime data (gitignored)
│   ├── sqlite/               # SQLite WAL database
│   ├── chroma/               # Chroma vector storage
│   └── uploads/              # Uploaded PDFs by UUID
└── pyproject.toml
```
