"""Ollama proxy service — fetches available models and checks health."""

from __future__ import annotations

import logging
import socket
from typing import Any

import httpx

from app.core.cache import TTLCache

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = "http://localhost:11434"

# 5-minute TTL cache for model list
model_cache: TTLCache[list[dict[str, Any]]] = TTLCache(ttl_seconds=300)


def check_ollama_status() -> bool:
    """Check if Ollama is reachable via a quick TCP connect."""
    try:
        with socket.create_connection(("localhost", 11434), timeout=2.0):
            return True
    except (TimeoutError, ConnectionRefusedError, OSError):
        return False


def _create_client() -> httpx.AsyncClient:
    """Create a new httpx AsyncClient (extracted for testability)."""
    return httpx.AsyncClient(timeout=httpx.Timeout(5.0))


async def fetch_models() -> list[dict[str, Any]]:
    """Fetch available models from Ollama GET /api/tags.

    Returns an empty list if Ollama is unreachable.
    """
    try:
        async with _create_client() as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if resp.status_code == 200:
                data = resp.json()
                models = data.get("models", [])
                return [
                    {
                        "name": m.get("name", ""),
                        "size": m.get("size", 0),
                        "modified_at": m.get("modified_at", ""),
                    }
                    for m in models
                ]
            return []
    except Exception as exc:
        logger.warning("Failed to fetch models from Ollama: %s", exc)
        return []


async def get_cached_models() -> list[dict[str, Any]]:
    """Return the cached model list, refreshing from Ollama if expired."""
    cached = model_cache.get("models")
    if cached is not None:
        return cached

    models = await fetch_models()
    if models:
        model_cache.set("models", models)
    return models
