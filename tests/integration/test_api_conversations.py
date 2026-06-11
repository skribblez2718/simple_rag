"""Integration tests for the conversations REST API."""

from __future__ import annotations

import io
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


def create_test_pdf_bytes() -> bytes:
    """Create a minimal valid PDF for testing."""
    return (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R/Resources<<>>>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
        b"0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
    )


@pytest.fixture
def app_client():
    """Create an ASGI test client with isolated temp storage."""
    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_conv.db"

    import app.db.schema as schema_mod

    original_path = schema_mod.DB_PATH
    schema_mod.DB_PATH = db_path
    schema_mod.init_schema(db_path)

    from app.main import app

    app.state.test_upload_root = upload_dir

    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")

    yield client, db_path, upload_dir

    schema_mod.DB_PATH = original_path
    shutil.rmtree(tmpdir, ignore_errors=True)


class TestConversationCRUD:
    """Conversation create, read, update, delete."""

    @pytest.mark.asyncio
    async def test_create_conversation_returns_201(self, app_client) -> None:
        """Creating a conversation should return 201 with the conversation object."""
        client, db_path, upload_dir = app_client

        resp = await client.post("/api/conversations")
        assert resp.status_code == 201
        data = resp.json()
        assert "id" in data
        assert data["title"] == "New Conversation"

    @pytest.mark.asyncio
    async def test_list_conversations_returns_paginated(self, app_client) -> None:
        """List should return paginated response structure."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/conversations")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert "page_size" in data

    @pytest.mark.asyncio
    async def test_get_conversation_returns_200(self, app_client) -> None:
        """Getting an existing conversation should return 200."""
        client, db_path, upload_dir = app_client

        # Create first
        create_resp = await client.post("/api/conversations")
        conv_id = create_resp.json()["id"]

        # Get it
        get_resp = await client.get(f"/api/conversations/{conv_id}")
        assert get_resp.status_code == 200
        data = get_resp.json()
        assert data["id"] == conv_id
        assert "title" in data
        assert "messages" in data

    @pytest.mark.asyncio
    async def test_get_nonexistent_conversation_returns_404(self, app_client) -> None:
        """Getting a nonexistent conversation should return 404."""
        client, db_path, upload_dir = app_client

        resp = await client.get(f"/api/conversations/{uuid.uuid4()}")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_rename_conversation(self, app_client) -> None:
        """PATCH should rename the conversation."""
        client, db_path, upload_dir = app_client

        # Create
        resp = await client.post("/api/conversations")
        conv_id = resp.json()["id"]

        # Rename
        patch_resp = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "Research on AI"},
        )
        assert patch_resp.status_code == 200
        data = patch_resp.json()
        assert data["title"] == "Research on AI"

    @pytest.mark.asyncio
    async def test_delete_conversation_returns_204(self, app_client) -> None:
        """Deleting a conversation should return 204."""
        client, db_path, upload_dir = app_client

        resp = await client.post("/api/conversations")
        conv_id = resp.json()["id"]

        del_resp = await client.delete(f"/api/conversations/{conv_id}")
        assert del_resp.status_code == 204

        # Verify gone
        get_resp = await client.get(f"/api/conversations/{conv_id}")
        assert get_resp.status_code == 404


class TestConversationDocuments:
    """Document scoping for conversations."""

    @pytest.mark.asyncio
    async def test_add_document_to_conversation(self, app_client) -> None:
        """POST should link a document to a conversation."""
        client, db_path, upload_dir = app_client

        # Create conversation
        conv_resp = await client.post("/api/conversations")
        conv_id = conv_resp.json()["id"]

        # Upload a document
        pdf_bytes = create_test_pdf_bytes()
        doc_resp = await client.post(
            "/api/documents",
            files={"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        doc_id = doc_resp.json()["id"]

        # Link document to conversation
        link_resp = await client.post(
            f"/api/conversations/{conv_id}/documents",
            json={"document_id": doc_id},
        )
        assert link_resp.status_code == 200

        # Verify
        get_resp = await client.get(f"/api/conversations/{conv_id}")
        data = get_resp.json()
        assert "documents" in data
        assert any(d["id"] == doc_id for d in data.get("documents", []))

    @pytest.mark.asyncio
    async def test_remove_document_from_conversation(self, app_client) -> None:
        """DELETE should unlink a document from a conversation."""
        client, db_path, upload_dir = app_client

        # Setup
        conv_resp = await client.post("/api/conversations")
        conv_id = conv_resp.json()["id"]

        pdf_bytes = create_test_pdf_bytes()
        doc_resp = await client.post(
            "/api/documents",
            files={"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        doc_id = doc_resp.json()["id"]

        # Link
        await client.post(
            f"/api/conversations/{conv_id}/documents",
            json={"document_id": doc_id},
        )

        # Unlink
        unlink_resp = await client.delete(
            f"/api/conversations/{conv_id}/documents/{doc_id}",
        )
        assert unlink_resp.status_code == 200

        # Verify
        get_resp = await client.get(f"/api/conversations/{conv_id}")
        data = get_resp.json()
        assert not any(d["id"] == doc_id for d in data.get("documents", []))
