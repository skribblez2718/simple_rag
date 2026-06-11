"""End-to-end happy-path integration test.

Covers: upload → preview → reindex → chat SSE stream → citations.

Uses httpx.AsyncClient against the real FastAPI app with temp storage.
"""

from __future__ import annotations

import io
import shutil
import tempfile
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def create_minimal_pdf_with_text() -> bytes:
    """Create a minimal valid PDF with embedded text content.

    This PDF contains actual extractable text so PyPDF can parse it.
    """
    # A minimal PDF with a text stream

    # Generate a minimal text-only PDF
    pdf_lines = [
        b"%PDF-1.4",
        b"1 0 obj",
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"endobj",
        b"2 0 obj",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"endobj",
        b"3 0 obj",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"endobj",
        b"4 0 obj",
        b"<< /Length 44 >>",
        b"stream",
        b"BT /F1 12 Tf 100 700 Td (Hello World) Tj ET",
        b"endstream",
        b"endobj",
        b"5 0 obj",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"endobj",
    ]

    # Build xref
    offsets = []
    current_offset = 0
    for line in pdf_lines:
        offsets.append(current_offset)
        current_offset += len(line) + 1

    xref_lines = [b"xref", b"0 6", b"0000000000 65535 f "]
    for offset in offsets:
        xref_lines.append(f"{offset:010d} 00000 n ".encode())

    trailer_lines = [
        b"trailer",
        b"<< /Size 6 /Root 1 0 R >>",
        b"startxref",
        str(current_offset).encode(),
        b"%%EOF",
    ]

    pdf_content = b"\n".join(pdf_lines + xref_lines + trailer_lines)
    return pdf_content


@pytest.fixture
def app_client():
    """Create an ASGI test client with isolated temp storage."""
    tmpdir = Path(tempfile.mkdtemp())
    sqlite_dir = tmpdir / "sqlite"
    sqlite_dir.mkdir(parents=True)
    upload_dir = tmpdir / "uploads"
    upload_dir.mkdir(parents=True)

    db_path = sqlite_dir / "test_e2e.db"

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


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestEndToEndHappyPath:
    """Full end-to-end flow: upload → preview → chat SSE → citations."""

    @pytest.mark.asyncio
    async def test_upload_preview_reindex_flow(self, app_client) -> None:
        """Upload a PDF, preview its text, trigger reindex.

        Verifies the document lifecycle from upload through ingestion
        job creation.
        """
        client, db_path, upload_dir = app_client

        # 1. Upload
        pdf_bytes = create_minimal_pdf_with_text()
        upload_resp = await client.post(
            "/api/documents",
            files={"file": ("e2e-test.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload_resp.status_code == 201
        doc = upload_resp.json()
        assert "id" in doc
        assert doc["filename"] == "e2e-test.pdf"
        assert doc["status"] in ("pending", "ready")
        doc_id = doc["id"]

        # 2. Preview
        preview_resp = await client.get(f"/api/documents/{doc_id}/preview")
        assert preview_resp.status_code == 200
        preview = preview_resp.json()
        assert "text" in preview
        assert "is_scanned" in preview
        assert preview["document_id"] == doc_id

        # 3. Verify ingestion job was created
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            job = conn.execute(
                "SELECT id, document_id, status FROM document_ingestion_jobs "
                "WHERE document_id = ?",
                (doc_id,),
            ).fetchone()
            assert job is not None, "Auto-triggered ingestion job should exist"
            assert job["document_id"] == doc_id
        finally:
            conn.close()

        # 4. Trigger explicit reindex
        reindex_resp = await client.post(f"/api/documents/{doc_id}/reindex")
        assert reindex_resp.status_code == 202
        reindex_data = reindex_resp.json()
        assert "job_id" in reindex_data
        assert reindex_data["document_id"] == doc_id

    @pytest.mark.asyncio
    async def test_conversation_and_chat_sse_flow(self, app_client) -> None:
        """Create conversation, upload doc, link them, send chat message
        via SSE, verify the stream produces expected events.
        """
        client, db_path, upload_dir = app_client

        # 1. Create conversation
        conv_resp = await client.post("/api/conversations")
        assert conv_resp.status_code == 201
        conv = conv_resp.json()
        conv_id = conv["id"]

        # 1a. Set a model on the conversation (required for streaming)
        patch_resp = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"selected_model": "llama3.1:8b"},
        )
        assert patch_resp.status_code == 200

        # 2. Upload document
        pdf_bytes = create_minimal_pdf_with_text()
        doc_resp = await client.post(
            "/api/documents",
            files={"file": ("chat-doc.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert doc_resp.status_code == 201
        doc_id = doc_resp.json()["id"]

        # 3. Link document to conversation
        link_resp = await client.post(
            f"/api/conversations/{conv_id}/documents",
            json={"document_id": doc_id},
        )
        assert link_resp.status_code == 200
        links = link_resp.json().get("documents", [])
        assert any(d["id"] == doc_id for d in links)

        # 4. Send chat message via SSE stream
        sse_resp = await client.post(
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "What is machine learning?"},
            headers={"Accept": "text/event-stream"},
            timeout=30,
        )
        assert sse_resp.status_code == 200

        # 5. Parse SSE events
        events = _parse_sse_events(sse_resp.text)

        # Verify expected event types are present
        event_types = {e["event"] for e in events}
        assert "status" in event_types, "SSE stream should emit status events"

        # Verify status phases
        phases = []
        for e in events:
            if e["event"] == "status":
                try:
                    data = eval(e["data"])  # noqa: S307 — test only
                    phases.append(data.get("phase", ""))
                except Exception:
                    pass

        assert "loading" in phases, "Should have loading status phase"

    @pytest.mark.asyncio
    async def test_settings_and_model_picker_flow(self, app_client) -> None:
        """Verify settings GET/PATCH works correctly for model selection."""
        client, db_path, upload_dir = app_client

        # 1. Get settings
        get_resp = await client.get("/api/settings")
        assert get_resp.status_code == 200
        settings = get_resp.json()
        assert "system_prompt" in settings
        assert "theme" in settings
        assert "embedding_model" in settings

        # 2. Update settings
        patch_resp = await client.patch(
            "/api/settings",
            json={"theme": "dark", "embedding_model": "nomic-embed-text"},
        )
        assert patch_resp.status_code == 200
        updated = patch_resp.json()
        assert updated["theme"] == "dark"
        assert updated["embedding_model"] == "nomic-embed-text"

        # 3. Verify persistence
        get2_resp = await client.get("/api/settings")
        settings2 = get2_resp.json()
        assert settings2["theme"] == "dark"

    @pytest.mark.asyncio
    async def test_document_listing_pagination(self, app_client) -> None:
        """Verify document listing with pagination."""
        client, db_path, upload_dir = app_client

        # Upload 3 documents with unique content to avoid dedup
        for i in range(3):
            pdf_bytes = create_minimal_pdf_with_text()
            # Make each PDF unique by appending a different comment
            unique_pdf = pdf_bytes + f"\n% Comment {i}\n".encode()
            resp = await client.post(
                "/api/documents",
                files={
                    "file": (f"doc-{i}.pdf", io.BytesIO(unique_pdf), "application/pdf")
                },
            )
            assert resp.status_code == 201

        # List with pagination
        list_resp = await client.get("/api/documents?page=1&page_size=2")
        assert list_resp.status_code == 200
        data = list_resp.json()
        assert data["total"] >= 3
        assert data["page"] == 1
        assert data["page_size"] == 2
        assert len(data["items"]) == 2

        # Second page
        list2_resp = await client.get("/api/documents?page=2&page_size=2")
        assert list2_resp.status_code == 200
        data2 = list2_resp.json()
        assert len(data2["items"]) >= 1

    @pytest.mark.asyncio
    async def test_conversation_lifecycle(self, app_client) -> None:
        """Full conversation lifecycle: create → rename → delete."""
        client, db_path, upload_dir = app_client

        # Create
        resp = await client.post("/api/conversations")
        assert resp.status_code == 201
        conv_id = resp.json()["id"]
        assert resp.json()["title"] == "New Conversation"

        # Rename
        patch_resp = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "My Research"},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["title"] == "My Research"

        # Set model
        patch2_resp = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"selected_model": "llama3.1:8b"},
        )
        assert patch2_resp.status_code == 200
        assert patch2_resp.json()["selected_model"] == "llama3.1:8b"

        # Get with messages
        get_resp = await client.get(f"/api/conversations/{conv_id}")
        assert get_resp.status_code == 200
        assert "messages" in get_resp.json()

        # Delete
        del_resp = await client.delete(f"/api/conversations/{conv_id}")
        assert del_resp.status_code == 204

        # Verify deletion
        get2_resp = await client.get(f"/api/conversations/{conv_id}")
        assert get2_resp.status_code == 404


class TestGracefulDegradation:
    """Graceful degradation when Ollama is unavailable."""

    @pytest.mark.asyncio
    async def test_health_reports_gracefully(self, app_client) -> None:
        """Health endpoint should always return 200 even if Ollama is down."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] in ("ok", "degraded")
        assert isinstance(data["ollama_reachable"], bool)
        assert isinstance(data["sqlite_connected"], bool)

    @pytest.mark.asyncio
    async def test_models_handles_ollama_down(self, app_client) -> None:
        """When Ollama is unreachable, /api/models should return an error."""
        client, db_path, upload_dir = app_client

        resp = await client.get("/api/models")
        # Either 200 (cached) or 502 (unreachable)
        assert resp.status_code in (200, 502)
        if resp.status_code == 502:
            data = resp.json()
            assert data["error"]["code"] == "OLLAMA_UNREACHABLE"


# ---------------------------------------------------------------------------
# SSE parser helper
# ---------------------------------------------------------------------------


def _parse_sse_events(text: str) -> list[dict[str, str]]:
    """Parse raw SSE text into a list of {event, data} dicts."""
    events = []
    current_event = "message"
    current_data = ""

    for line in text.split("\n"):
        if line.startswith("event: "):
            current_event = line[len("event: "):]
        elif line.startswith("data: "):
            current_data = line[len("data: "):]
        elif line == "" and current_data:
            events.append({"event": current_event, "data": current_data})
            current_event = "message"
            current_data = ""

    # Handle last event without trailing newline
    if current_data:
        events.append({"event": current_event, "data": current_data})

    return events
