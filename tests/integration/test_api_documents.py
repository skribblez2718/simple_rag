"""Integration tests for the documents REST API.

Tests run against a real FastAPI TestClient or httpx.AsyncClient using an
in-memory / temp database and upload directory.
"""

# ruff: noqa: E501

from __future__ import annotations

import io
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def create_test_pdf_bytes(num_pages: int = 1) -> bytes:
    """Create a minimal valid PDF for testing."""
    # A minimal single-page PDF
    pdf_content = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R/Resources<<>>>>endobj\n"
        b"xref\n"
        b"0 4\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\n"
        b"startxref\n"
        b"190\n"
        b"%%EOF"
    )
    return pdf_content


def create_fake_app():
    """Create a fully configured FastAPI app for testing with temp paths."""

    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)
    chroma_dir = tmpdir / "chroma"
    chroma_dir.mkdir(parents=True)

    # Patch paths before importing app
    import app.db.schema as schema_mod

    db_path = sqlite_dir / "test_docs.db"

    # Monkey-patch DB_PATH for testing
    schema_mod.DB_PATH = db_path
    schema_mod.init_schema(db_path)

    # Now we also need to override the upload path in the app
    # For integration tests we use a different approach — we use ASGITransport
    return tmpdir, db_path


@pytest.fixture
def app_client():
    """Create an ASGI test client with isolated temp storage."""
    from pathlib import Path

    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_docs.db"

    # Monkey-patch before importing the app module
    import app.db.schema as schema_mod

    original_db_path = schema_mod.DB_PATH
    schema_mod.DB_PATH = db_path

    # Re-init schema for test
    schema_mod.init_schema(db_path)

    # Import the app
    from app.main import app

    # Store our temp paths on app state
    app.state.test_upload_root = upload_dir

    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")

    yield client, db_path, upload_dir

    # Cleanup
    schema_mod.DB_PATH = original_db_path
    shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


class TestUploadDocument:
    """POST /api/documents — document upload."""

    @pytest.mark.asyncio
    async def test_upload_valid_pdf_returns_201(self, app_client) -> None:
        """Uploading a valid PDF should return 201 with document metadata."""
        client, db_path, upload_dir = app_client

        pdf_bytes = create_test_pdf_bytes()
        resp = await client.post(
            "/api/documents",
            files={"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )

        assert resp.status_code == 201
        data = resp.json()
        assert "id" in data
        assert data["filename"] == "test.pdf"
        assert data["mime_type"] == "application/pdf"
        assert data["status"] in ("pending", "ready")

    @pytest.mark.asyncio
    async def test_upload_rejects_unsupported_mime(self, app_client) -> None:
        """Unsupported file types should return 415."""
        client, db_path, upload_dir = app_client

        resp = await client.post(
            "/api/documents",
            files={"file": ("test.exe", io.BytesIO(b"MZ\x90\x00"), "application/x-msdownload")},
        )

        assert resp.status_code == 415
        data = resp.json()
        assert data["error"]["code"] == "INVALID_FILE_TYPE"

    @pytest.mark.asyncio
    async def test_upload_rejects_legacy_format(self, app_client) -> None:
        """Legacy binary formats (.doc) should return 415."""
        client, db_path, upload_dir = app_client

        resp = await client.post(
            "/api/documents",
            files={"file": ("legacy.doc", io.BytesIO(b"\xd0\xcf\x11\xe0"), "application/msword")},
        )

        assert resp.status_code == 415
        data = resp.json()
        assert data["error"]["code"] == "INVALID_FILE_TYPE"

    @pytest.mark.asyncio
    async def test_upload_rejects_invalid_magic_bytes(self, app_client) -> None:
        """Files that don't start with %PDF- should return 415."""
        client, db_path, upload_dir = app_client

        resp = await client.post(
            "/api/documents",
            files={
                "file": ("fake.pdf", io.BytesIO(b"This is not a PDF file at all"), "application/pdf")
            },
        )

        assert resp.status_code == 415
        data = resp.json()
        assert data["error"]["code"] == "INVALID_FILE_TYPE"

    @pytest.mark.asyncio
    async def test_upload_rejects_over_100mb(self, app_client) -> None:
        """Files over 100 MB should be rejected with 413."""
        client, db_path, upload_dir = app_client

        # Test with a file that claims to be PDF but validate logic works.
        # The validation checks file_size from the read bytes, so we test
        # with a small file that has PDF magic bytes but invalid size.
        # For the actual size gate, a 100MB+ file would be rejected.
        # This test validates the file size gate exists in the validation layer.
        from app.core.errors import AppError
        from app.services.deduplication import MAX_FILE_SIZE, validate_pdf_upload

        # Unit-level validation test
        try:
            validate_pdf_upload(
                filename="test.pdf",
                content_type="application/pdf",
                file_content=b"%PDF-1.4\n",
                file_size=MAX_FILE_SIZE + 1,
            )
            assert False, "Should have raised"
        except AppError as exc:
            assert exc.code == "FILE_TOO_LARGE"
            assert exc.status_code == 413


class TestListDocuments:
    """GET /api/documents — paginated listing."""

    @pytest.mark.asyncio
    async def test_list_documents_returns_paginated_response(self, app_client) -> None:
        """Should return paginated list with correct structure."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/documents?page=1&page_size=10")

        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert "page_size" in data
        assert isinstance(data["items"], list)

    @pytest.mark.asyncio
    async def test_list_documents_empty_state(self, app_client) -> None:
        """Empty database should return empty items list."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/documents")

        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == []
        assert data["total"] == 0
        assert data["page"] == 1


class TestGetDocument:
    """GET /api/documents/{id} — single document."""

    @pytest.mark.asyncio
    async def test_get_nonexistent_document_returns_404(self, app_client) -> None:
        """Requesting a nonexistent document should return 404."""
        client, db_path, upload_dir = app_client

        fake_id = str(uuid.uuid4())
        resp = await client.get(f"/api/documents/{fake_id}")

        assert resp.status_code == 404
        data = resp.json()
        assert data["error"]["code"] == "DOCUMENT_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_get_document_with_invalid_uuid_returns_404(self, app_client) -> None:
        """Non-UUID document IDs should return 404 (not 500)."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/documents/not-a-uuid")

        assert resp.status_code in (404, 422)


class TestDeleteDocument:
    """DELETE /api/documents/{id} — document deletion."""

    @pytest.mark.asyncio
    async def test_delete_document_returns_204(self, app_client) -> None:
        """Deleting an existing document should return 204."""
        client, db_path, upload_dir = app_client

        # First upload a document
        pdf_bytes = create_test_pdf_bytes()
        upload_resp = await client.post(
            "/api/documents",
            files={"file": ("to_delete.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload_resp.status_code == 201
        doc_id = upload_resp.json()["id"]

        # Now delete it
        delete_resp = await client.delete(f"/api/documents/{doc_id}")
        assert delete_resp.status_code == 204

    @pytest.mark.asyncio
    async def test_delete_nonexistent_document_returns_404(self, app_client) -> None:
        """Deleting a nonexistent document should return 404."""
        client, db_path, upload_dir = app_client

        fake_id = str(uuid.uuid4())
        resp = await client.delete(f"/api/documents/{fake_id}")

        assert resp.status_code == 404
        data = resp.json()
        assert data["error"]["code"] == "DOCUMENT_NOT_FOUND"


class TestUploadAutoTriggersIngestion:
    """POST /api/documents — auto-triggers ingestion on upload."""

    @pytest.mark.asyncio
    async def test_upload_creates_ingestion_job(self, app_client) -> None:
        """Uploading a PDF should automatically create an ingestion job."""
        client, db_path, upload_dir = app_client

        pdf_bytes = create_test_pdf_bytes()
        resp = await client.post(
            "/api/documents",
            files={"file": ("auto-ingest-test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert resp.status_code == 201
        data = resp.json()
        doc_id = data["id"]

        # Verify an ingestion job was automatically created
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT id, document_id, status FROM document_ingestion_jobs WHERE document_id = ?",
                (doc_id,),
            ).fetchone()
            assert row is not None, "Ingestion job should be auto-created on upload"
            assert row["document_id"] == doc_id
            assert row["status"] in ("pending", "running", "ready", "error")
        finally:
            conn.close()


class TestDocumentPreview:
    """GET /api/documents/{id}/preview — text preview."""

    @pytest.mark.asyncio
    async def test_preview_nonexistent_returns_404(self, app_client) -> None:
        """Preview of nonexistent document should return 404."""
        client, db_path, upload_dir = app_client

        fake_id = str(uuid.uuid4())
        resp = await client.get(f"/api/documents/{fake_id}/preview")

        assert resp.status_code == 404


class TestDocumentReindex:
    """POST /api/documents/{id}/reindex — trigger reindexing."""

    @pytest.mark.asyncio
    async def test_reindex_nonexistent_returns_404(self, app_client) -> None:
        """Reindexing a nonexistent document should return 404."""
        client, db_path, upload_dir = app_client

        fake_id = str(uuid.uuid4())
        resp = await client.post(f"/api/documents/{fake_id}/reindex")

        assert resp.status_code == 404
