"""Health-check endpoint helpers.

GET /api/health returns dependency status for Ollama, SQLite, and Chroma.
"""

from __future__ import annotations

from typing import Any


def build_health_response(
    *,
    ollama_reachable: bool,
    embedding_model_available: bool,
    sqlite_connected: bool,
    chroma_accessible: bool,
) -> dict[str, Any]:
    """Build the health-check response dict.

    Status is ``"ok"`` when all dependencies are healthy, ``"degraded"``
    otherwise.
    """
    all_healthy = (
        ollama_reachable and embedding_model_available and sqlite_connected and chroma_accessible
    )
    return {
        "status": "ok" if all_healthy else "degraded",
        "ollama_reachable": ollama_reachable,
        "embedding_model_available": embedding_model_available,
        "sqlite_connected": sqlite_connected,
        "chroma_accessible": chroma_accessible,
    }
