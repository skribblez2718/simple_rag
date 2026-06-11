"""Simple RAG FastAPI application — local-first, citation-first RAG chat.

Architecture:
- FastAPI on 127.0.0.1:8000
- SQLite (WAL mode) for metadata
- Chroma PersistentClient for vector storage
- Ollama for chat + embeddings (localhost:11434)
- LangGraph for orchestration
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.conversations import router as conversations_router
from app.api.documents import router as documents_router
from app.api.health import build_health_response
from app.api.messages import router as messages_router
from app.api.settings import router as settings_router
from app.core.errors import AppError, error_response
from app.db.schema import init_schema
from app.services.ollama_proxy import check_ollama_status, get_cached_models

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CORS_ORIGINS = sorted(
    {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    }
)

CSP_DIRECTIVES = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "frame-src 'none'; "
    "object-src 'none'"
)

# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle."""
    # Startup
    logger.info("Initializing SQLite schema...")
    init_schema()
    logger.info("SQLite schema ready (journal_mode=WAL)")

    logger.info("Checking Chroma accessibility...")
    try:
        import chromadb

        app.state.chroma_client = chromadb.PersistentClient(
            path="data/chroma",
        )
        app.state.chroma_collection = app.state.chroma_client.get_or_create_collection(
            name="rag_chunks",
            metadata={"hnsw:space": "cosine"},
        )
        logger.info("Chroma PersistentClient ready (collection: rag_chunks)")
    except Exception as exc:
        logger.warning("Chroma initialization failed: %s", exc)
        app.state.chroma_client = None
        app.state.chroma_collection = None

    yield

    # Shutdown
    logger.info("Shutting down...")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Simple RAG API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware — must be added first
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


# CSP middleware
@app.middleware("http")
async def add_csp_header(request: Request, call_next):
    """Add Content-Security-Policy header to all responses."""
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP_DIRECTIVES
    return response


# Custom exception handler — sanitized error responses, no stack traces
@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(exc),
    )


@app.exception_handler(404)
async def not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={
            "error": {
                "code": "NOT_FOUND",
                "message": "The requested resource was not found.",
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all: log the full error, return sanitized response."""
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}},
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

# Register routers
app.include_router(documents_router)
app.include_router(conversations_router)
app.include_router(messages_router)
app.include_router(settings_router)


@app.get("/api/health")
async def health():
    """Return dependency health status."""
    ollama_reachable = check_ollama_status()

    # Check embedding model availability
    embedding_model_available = False
    if ollama_reachable:
        models = await get_cached_models()
        embedding_model_available = any(
            "embed" in m.get("name", "").lower() or "nomic" in m.get("name", "").lower()
            for m in models
        )

    # Check SQLite (always True if we got this far)
    sqlite_connected = True

    # Check Chroma
    chroma_accessible = getattr(app.state, "chroma_client", None) is not None

    return build_health_response(
        ollama_reachable=ollama_reachable,
        embedding_model_available=embedding_model_available,
        sqlite_connected=sqlite_connected,
        chroma_accessible=chroma_accessible,
    )


@app.get("/api/models")
async def list_models():
    """Proxy Ollama /api/tags with 5-min TTL cache.

    Returns 502 with OLLAMA_UNREACHABLE error when Ollama is down.
    """
    if not check_ollama_status():
        raise AppError(
            code="OLLAMA_UNREACHABLE",
            status_code=502,
        )

    models = await get_cached_models()
    if not models:
        raise AppError(
            code="OLLAMA_UNREACHABLE",
            status_code=502,
        )

    return models
