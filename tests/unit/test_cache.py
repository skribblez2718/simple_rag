"""Unit tests for TTL cache used by model proxy."""

from __future__ import annotations

import time


class TestTTLCache:
    """Tests for the in-memory TTL cache."""

    def test_cache_get_miss_returns_none(self) -> None:
        """Cache miss should return None."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        assert cache.get("nonexistent") is None

    def test_cache_set_and_get(self) -> None:
        """Setting a value should make it retrievable."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        cache.set("key1", "value1")
        assert cache.get("key1") == "value1"

    def test_cache_overwrite(self) -> None:
        """Setting an existing key should overwrite."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        cache.set("key1", "old")
        cache.set("key1", "new")
        assert cache.get("key1") == "new"

    def test_cache_expiry(self) -> None:
        """Cache entry should expire after TTL."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=0.01)
        cache.set("key1", "value1")
        time.sleep(0.02)
        assert cache.get("key1") is None

    def test_cache_clear(self) -> None:
        """Clear should remove all entries."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.clear()
        assert cache.get("key1") is None
        assert cache.get("key2") is None

    def test_cache_delete_single_key(self) -> None:
        """Delete should remove a specific key."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.delete("key1")
        assert cache.get("key1") is None
        assert cache.get("key2") == "value2"

    def test_cache_size(self) -> None:
        """Size should reflect the number of entries."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        assert cache.size() == 0
        cache.set("key1", "value1")
        assert cache.size() == 1
        cache.set("key2", "value2")
        assert cache.size() == 2

    def test_cache_with_different_types(self) -> None:
        """Cache should work with different value types."""
        from app.core.cache import TTLCache

        cache_int = TTLCache[int](ttl_seconds=300)
        cache_int.set("num", 42)
        assert cache_int.get("num") == 42

        cache_dict = TTLCache[dict](ttl_seconds=300)
        data = {"name": "test", "count": 5}
        cache_dict.set("data", data)
        assert cache_dict.get("data") == data

    def test_cache_get_with_default(self) -> None:
        """Cache.get should support a default value."""
        from app.core.cache import TTLCache

        cache = TTLCache[str](ttl_seconds=300)
        assert cache.get("nonexistent", "default") == "default"
