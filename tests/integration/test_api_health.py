"""Integration tests for the /api/health endpoint."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient


class TestApiHealth:
    """Integration tests for GET /api/health."""

    @pytest.fixture
    async def client(self) -> AsyncClient:
        """Create an async HTTP client pointed at the FastAPI app."""
        from app.main import app

        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://testserver")

    @pytest.mark.asyncio
    async def test_health_endpoint_returns_200(self, client: AsyncClient) -> None:
        """Health endpoint should return 200 OK."""
        response = await client.get("/api/health")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_health_endpoint_returns_json(self, client: AsyncClient) -> None:
        """Health endpoint should return valid JSON with required fields."""
        response = await client.get("/api/health")
        data = response.json()

        assert "status" in data
        assert "ollama_reachable" in data
        assert "embedding_model_available" in data
        assert "sqlite_connected" in data
        assert "chroma_accessible" in data

    @pytest.mark.asyncio
    async def test_health_endpoint_status_is_string(self, client: AsyncClient) -> None:
        """Status field should be a string ('ok' or 'degraded')."""
        response = await client.get("/api/health")
        data = response.json()

        assert data["status"] in ("ok", "degraded")

    @pytest.mark.asyncio
    async def test_health_endpoint_booleans_are_bool(self, client: AsyncClient) -> None:
        """Boolean fields should be actual Python booleans, not strings."""
        response = await client.get("/api/health")
        data = response.json()

        assert isinstance(data["ollama_reachable"], bool)
        assert isinstance(data["embedding_model_available"], bool)
        assert isinstance(data["sqlite_connected"], bool)
        assert isinstance(data["chroma_accessible"], bool)
