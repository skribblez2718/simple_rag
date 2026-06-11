"""Integration tests for Bug 2 (POST /conversations respects body)
and Bug 10 (SSE returns 400 when no model selected).

These tests use isolated temp databases via the app_client fixture.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def app_client():
    """Create an ASGI test client with isolated temp storage."""
    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)
    chroma_dir = tmpdir / "chroma"
    chroma_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_bugfix.db"

    # Patch paths before importing app
    import app.db.schema as schema_mod
    import app.services.deduplication as dedup_mod

    orig_db_path = schema_mod.DB_PATH
    orig_upload_base = dedup_mod.UPLOAD_BASE

    schema_mod.DB_PATH = db_path
    dedup_mod.UPLOAD_BASE = upload_dir

    try:
        # Initialize schema
        schema_mod.init_schema(db_path)

        from app.main import app

        transport = ASGITransport(app=app)
        client = AsyncClient(transport=transport, base_url="http://testserver")

        yield client, db_path, upload_dir
    finally:
        # Restore paths
        schema_mod.DB_PATH = orig_db_path
        dedup_mod.UPLOAD_BASE = orig_upload_base

        # Cleanup
        shutil.rmtree(tmpdir, ignore_errors=True)


class TestConversationCreateWithBody:
    """Bug 2: POST /conversations should accept an optional body."""

    @pytest.mark.asyncio
    async def test_create_conversation_with_title(self, app_client) -> None:
        """POST /api/conversations with {"title": "My Topic"} should set the title."""
        client, db_path, upload_dir = app_client

        response = await client.post(
            "/api/conversations",
            json={"title": "My Topic"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "My Topic"

    @pytest.mark.asyncio
    async def test_create_conversation_with_model(self, app_client) -> None:
        """POST /api/conversations with {"selected_model": "llama3.1:8b"} should set the model."""
        client, db_path, upload_dir = app_client

        response = await client.post(
            "/api/conversations",
            json={"selected_model": "llama3.1:8b"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["selected_model"] == "llama3.1:8b"

    @pytest.mark.asyncio
    async def test_create_conversation_without_body(self, app_client) -> None:
        """POST /api/conversations without body should still work."""
        client, db_path, upload_dir = app_client

        response = await client.post("/api/conversations")
        assert response.status_code == 201

    @pytest.mark.asyncio
    async def test_create_conversation_with_both(self, app_client) -> None:
        """POST with both title and model."""
        client, db_path, upload_dir = app_client

        response = await client.post(
            "/api/conversations",
            json={"title": "Research Notes", "selected_model": "mistral:7b"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Research Notes"
        assert data["selected_model"] == "mistral:7b"


class TestSSEModelValidation:
    """Bug 10: SSE should return 400 with structured error when no model selected."""

    @pytest.mark.asyncio
    async def test_sse_rejects_empty_model(self, app_client) -> None:
        """SSE endpoint should return 400 when conversation has no model."""
        client, db_path, upload_dir = app_client

        # Create a conversation without a model
        resp = await client.post("/api/conversations")
        conv_id = resp.json()["id"]

        # Try to stream without model selected — should fail
        response = await client.post(
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "Hello"},
            headers={"Accept": "text/event-stream"},
        )
        assert response.status_code == 400
        data = response.json()
        assert "error" in data
        assert data["error"]["code"] == "MODEL_NOT_SELECTED"

    @pytest.mark.asyncio
    async def test_sse_accepts_with_model_set(self, app_client) -> None:
        """SSE endpoint should accept when conversation has a model (even if Ollama is down)."""
        client, db_path, upload_dir = app_client

        # Create with a model
        resp = await client.post(
            "/api/conversations",
            json={"selected_model": "llama3.1:8b"},
        )
        conv_id = resp.json()["id"]

        # Stream should start (may fail later due to Ollama, but 200 at first)
        response = await client.post(
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "Hello"},
            headers={"Accept": "text/event-stream"},
            timeout=10,
        )
        # 200 means validation passed — content may error in SSE due to Ollama
        assert response.status_code == 200
