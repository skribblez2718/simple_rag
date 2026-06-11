"""Integration tests for server configuration (CORS, CSP, error handling)."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient


class TestServerConfig:
    """Integration tests for server-level configuration."""

    @pytest.fixture
    async def client(self) -> AsyncClient:
        """Create an async HTTP client pointed at the FastAPI app."""
        from app.main import app

        transport = ASGITransport(app=app)
        return AsyncClient(transport=transport, base_url="http://testserver")

    # ------------------------------------------------------------------
    # CORS
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_cors_preflight_returns_200(self, client: AsyncClient) -> None:
        """OPTIONS preflight should return 200 with CORS headers."""
        response = await client.options(
            "/api/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_cors_headers_present_on_get(self, client: AsyncClient) -> None:
        """CORS headers should be present on GET responses."""
        response = await client.get(
            "/api/health",
            headers={"Origin": "http://localhost:5173"},
        )
        assert "access-control-allow-origin" in response.headers
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"

    @pytest.mark.asyncio
    async def test_cors_disallowed_origin(self, client: AsyncClient) -> None:
        """Disallowed origins should NOT have access-control-allow-origin."""
        response = await client.get(
            "/api/health",
            headers={"Origin": "https://evil.example.com"},
        )
        # CORS middleware should not include allow-origin for disallowed origins
        assert "access-control-allow-origin" not in response.headers

    # ------------------------------------------------------------------
    # CSP
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_csp_header_present(self, client: AsyncClient) -> None:
        """Content-Security-Policy header should be present on all responses."""
        response = await client.get("/api/health")
        assert "content-security-policy" in response.headers

    @pytest.mark.asyncio
    async def test_csp_header_content(self, client: AsyncClient) -> None:
        """CSP header should include default-src and script-src directives."""
        response = await client.get("/api/health")
        csp = response.headers["content-security-policy"]
        assert "default-src" in csp
        assert "script-src" in csp

    # ------------------------------------------------------------------
    # Error handling
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_404_returns_error_structure(self, client: AsyncClient) -> None:
        """404 responses should follow the structured error format."""
        response = await client.get("/api/nonexistent")
        assert response.status_code == 404
        data = response.json()
        assert "error" in data
        assert "code" in data["error"]
        assert "message" in data["error"]

    @pytest.mark.asyncio
    async def test_error_response_no_stack_trace(self, client: AsyncClient) -> None:
        """Error responses should not contain stack traces."""
        response = await client.get("/api/nonexistent")
        data = response.json()
        error_str = str(data)
        assert "Traceback" not in error_str

    # ------------------------------------------------------------------
    # Entry-point from own directory
    # ------------------------------------------------------------------

    def test_main_module_can_be_imported(self) -> None:
        """The app main module should be importable."""
        from app.main import app

        assert app.title == "Simple RAG API"
