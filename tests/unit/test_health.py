"""Unit tests for app health endpoint logic."""

from __future__ import annotations


class TestHealthResponse:
    """Health check returns correct dependency status structure."""

    def test_health_response_has_required_fields(self) -> None:
        """Health endpoint response must contain all dependency fields."""
        # Expected structure (will be defined in app/core/errors.py -> app/api/health.py)
        from app.api.health import build_health_response

        result = build_health_response(
            ollama_reachable=True,
            embedding_model_available=True,
            sqlite_connected=True,
            chroma_accessible=True,
        )

        assert result["status"] == "ok"
        assert result["ollama_reachable"] is True
        assert result["embedding_model_available"] is True
        assert result["sqlite_connected"] is True
        assert result["chroma_accessible"] is True

    def test_health_response_degraded_when_ollama_down(self) -> None:
        """When Ollama is unreachable, status should be degraded."""
        from app.api.health import build_health_response

        result = build_health_response(
            ollama_reachable=False,
            embedding_model_available=False,
            sqlite_connected=True,
            chroma_accessible=True,
        )

        assert result["status"] == "degraded"
        assert result["ollama_reachable"] is False
        assert result["embedding_model_available"] is False
        assert result["sqlite_connected"] is True
        assert result["chroma_accessible"] is True

    def test_health_response_degraded_when_sqlite_down(self) -> None:
        """When SQLite is unreachable, status should be degraded."""
        from app.api.health import build_health_response

        result = build_health_response(
            ollama_reachable=True,
            embedding_model_available=True,
            sqlite_connected=False,
            chroma_accessible=True,
        )

        assert result["status"] == "degraded"
        assert result["sqlite_connected"] is False

    def test_health_response_degraded_when_chroma_down(self) -> None:
        """When Chroma is unreachable, status should be degraded."""
        from app.api.health import build_health_response

        result = build_health_response(
            ollama_reachable=True,
            embedding_model_available=True,
            sqlite_connected=True,
            chroma_accessible=False,
        )

        assert result["status"] == "degraded"
        assert result["chroma_accessible"] is False
