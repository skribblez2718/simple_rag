"""In-memory TTL (Time-To-Live) cache.

Provides a simple, thread-safe cache with per-entry expiration used for
caching Ollama model lists and conversation lists.
"""

from __future__ import annotations

import threading
import time
from typing import Generic, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    """A simple in-memory cache with per-entry TTL expiration.

    Thread-safe via a lock. Entries expire after ``ttl_seconds`` from the
    moment they were set.  Expired entries are lazily cleaned up on ``get``.
    """

    def __init__(self, ttl_seconds: float = 300) -> None:
        self._ttl = ttl_seconds
        self._store: dict[str, tuple[float, T]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, default: T | None = None) -> T | None:
        """Return the value for *key* if not expired, else *default*."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return default
            timestamp, value = entry
            if time.monotonic() - timestamp > self._ttl:
                del self._store[key]
                return default
            return value

    def set(self, key: str, value: T) -> None:
        """Store *value* at *key* with a fresh timestamp."""
        with self._lock:
            self._store[key] = (time.monotonic(), value)

    def delete(self, key: str) -> None:
        """Remove *key* from the cache (no-op if absent)."""
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        """Remove all entries."""
        with self._lock:
            self._store.clear()

    def size(self) -> int:
        """Return the number of entries (including expired, before cleanup)."""
        with self._lock:
            return len(self._store)
