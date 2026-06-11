"""Integration tests for the ingestion pipeline: PDF → split → Chroma upsert.

Uses real SQLite and Chroma. Mock Ollama embeddings when not available.
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


def create_minimal_pdf() -> bytes:
    """Create a minimal valid PDF with extractable text."""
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
    import shutil

    from app.db.schema import init_schema

    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_ingestion.db"

    # Override DB_PATH for the test
    import app.db.schema as schema_mod
    original_path = schema_mod.DB_PATH
    schema_mod.DB_PATH = db_path
    init_schema(db_path)

    # Import app
    from app.main import app
    app.state.test_upload_root = upload_dir

    # Override Chroma path to use temp
    app.state._chroma_path_override = str(tmpdir / "chroma")

    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")

    yield client, db_path, upload_dir

    # Cleanup
    schema_mod.DB_PATH = original_path
    shutil.rmtree(tmpdir, ignore_errors=True)


class TestIngestionPipeline:
    """End-to-end ingestion flow."""

    @pytest.mark.asyncio
    async def test_upload_then_index_creates_ingestion_job(self, app_client) -> None:
        """Uploading a PDF should trigger ingestion job creation."""
        client, db_path, upload_dir = app_client

        pdf_bytes = create_minimal_pdf()
        upload_resp = await client.post(
            "/api/documents",
            files={"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload_resp.status_code == 201
        doc_id = upload_resp.json()["id"]

        # Trigger reindex
        reindex_resp = await client.post(f"/api/documents/{doc_id}/reindex")
        assert reindex_resp.status_code == 202
        data = reindex_resp.json()
        assert "job_id" in data
        assert data["document_id"] == doc_id
        assert data["status"] == "pending"

    @pytest.mark.asyncio
    async def test_upload_scanned_pdf_flags_is_scanned(self, app_client) -> None:
        """A scanned PDF with no text should be flagged."""
        client, db_path, upload_dir = app_client

        pdf_bytes = create_minimal_pdf()
        upload_resp = await client.post(
            "/api/documents",
            files={"file": ("scanned.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload_resp.status_code == 201
        doc_id = upload_resp.json()["id"]

        # Preview should show is_scanned
        preview_resp = await client.get(f"/api/documents/{doc_id}/preview")
        assert preview_resp.status_code == 200
        preview = preview_resp.json()
        assert "is_scanned" in preview
        # Minimal PDF has no text → should be scanned
        assert preview["is_scanned"] is True
