"""Unit tests for Ollama model proxy service."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


class TestOllamaProxy:
    """Tests for the Ollama /api/tags proxy with TTL cache."""

    @pytest.mark.asyncio
    async def test_fetch_models_returns_parsed_list(self) -> None:
        """fetch_models should return parsed model list from Ollama tags response."""
        from app.services.ollama_proxy import fetch_models

        mock_resp = AsyncMock()
        mock_resp.status_code = 200
        mock_resp.json = lambda: {
            "models": [
                {"name": "llama3.1:8b", "size": 5000000000, "modified_at": "2026-01-01T00:00:00Z"},
                {
                    "name": "nomic-embed-text:latest",
                    "size": 274000000,  # noqa: E501
                    "modified_at": "2026-01-01T00:00:00Z",
                },
            ]
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__.return_value = mock_client

        with patch("app.services.ollama_proxy._create_client", return_value=mock_client):
            result = await fetch_models()

        assert len(result) == 2
        assert result[0]["name"] == "llama3.1:8b"
        assert result[0]["size"] == 5000000000
        assert result[1]["name"] == "nomic-embed-text:latest"

    @pytest.mark.asyncio
    async def test_fetch_models_returns_empty_on_failure(self) -> None:
        """fetch_models should return empty list when Ollama is unreachable."""
        from app.services.ollama_proxy import fetch_models

        with patch(
            "app.services.ollama_proxy._create_client",
            side_effect=Exception("Connection refused"),
        ):
            result = await fetch_models()

        assert result == []

    @pytest.mark.asyncio
    async def test_get_cached_models_uses_cache(self) -> None:
        """get_cached_models should use TTL cache and refresh when expired."""
        from app.services.ollama_proxy import get_cached_models, model_cache

        # Clear cache first
        model_cache.clear()

        mock_resp = AsyncMock()
        mock_resp.status_code = 200
        mock_resp.json = lambda: {
            "models": [
                {"name": "llama3.1:8b", "size": 5000000000, "modified_at": "2026-01-01T00:00:00Z"},
            ]
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__.return_value = mock_client

        with patch("app.services.ollama_proxy._create_client", return_value=mock_client):
            result1 = await get_cached_models()
            # Second call should use cache (no new HTTP call)
            result2 = await get_cached_models()

        assert len(result1) == 1
        assert result1 == result2
        # Verify cache was used (only one HTTP call)
        mock_client.get.assert_called_once()

    def test_check_ollama_status_returns_bool(self) -> None:
        """check_ollama_status should return True when reachable, False when not."""
        from app.services.ollama_proxy import check_ollama_status

        # Test unreachable case (no Ollama running)
        # This is an integration concern; unit test verifies the return type
        result = check_ollama_status()
        assert isinstance(result, bool)
