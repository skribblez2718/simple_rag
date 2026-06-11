"""Integration tests for the /api/models endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient


class TestApiModels:
    """Integration tests for GET /api/models."""

    @pytest.fixture
    async def client(self) -> AsyncClient:
        """Create an async HTTP client pointed at the FastAPI app."""
        from app.main import app

        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://testserver")

    @pytest.mark.asyncio
    async def test_models_endpoint_returns_200(self, client: AsyncClient) -> None:
        """Models endpoint should return 200 when Ollama is reachable."""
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
            response = await client.get("/api/models")
            assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_models_endpoint_returns_array(self, client: AsyncClient) -> None:
        """Models endpoint should return a JSON array of models."""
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
            response = await client.get("/api/models")
            data = response.json()

            assert isinstance(data, list)
            assert len(data) > 0
            assert "name" in data[0]

    @pytest.mark.asyncio
    async def test_models_endpoint_returns_502_when_ollama_down(self, client: AsyncClient) -> None:
        """Models endpoint should return 502 when Ollama is unreachable."""
        from app.services.ollama_proxy import model_cache

        # Clear cache so we don't return stale data
        model_cache.clear()

        with (
            patch("app.services.ollama_proxy.check_ollama_status", return_value=True),
            patch(
                "app.services.ollama_proxy._create_client",
                side_effect=Exception("Connection refused"),
            ),
        ):
            response = await client.get("/api/models")
            assert response.status_code == 502
            data = response.json()
            assert data["error"]["code"] == "OLLAMA_UNREACHABLE"
