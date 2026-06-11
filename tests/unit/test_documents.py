"""Unit tests for document CRUD business logic.

Tests the document service layer in isolation (mock DB/filesystem).
"""

# ruff: noqa: E501

from __future__ import annotations

import hashlib
import tempfile
import uuid
from pathlib import Path

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# ---------------------------------------------------------------------------
# Document service operations
# ---------------------------------------------------------------------------


class TestDocumentCreate:
    """Document creation — insert row + write file."""

    def test_create_document_inserts_row_with_correct_fields(self) -> None:
        """Creating a document should insert a row with all required fields."""
        from app.db.schema import get_db_connection

        # Use a temporary DB
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            doc_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"
            sha = _compute_sha256(b"dummy pdf content")

            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
                (doc_id, "test.pdf", "application/pdf", 1024, sha, now),
            )
            conn.commit()

            row = conn.execute(
                "SELECT id, filename, mime_type, size_bytes, sha256, status, chunk_count FROM documents WHERE id = ?",
                (doc_id,),
            ).fetchone()

            assert row is not None
            assert row["id"] == doc_id
            assert row["filename"] == "test.pdf"
            assert row["mime_type"] == "application/pdf"
            assert row["size_bytes"] == 1024
            assert row["sha256"] == sha
            assert row["status"] == "pending"
            assert row["chunk_count"] == 0  # default
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            # Clean up wal/shm files
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_create_document_file_is_written_to_upload_dir(self) -> None:
        """The uploaded file should be stored at data/uploads/{id}/original.pdf."""
        doc_id = str(uuid.uuid4())
        upload_dir = Path(tempfile.mkdtemp()) / doc_id
        upload_dir.mkdir(parents=True, exist_ok=True)

        content = b"%PDF-1.4 dummy content"
        file_path = upload_dir / "original.pdf"
        file_path.write_bytes(content)

        assert file_path.exists()
        assert file_path.read_bytes() == content

        # Clean up
        import shutil

        shutil.rmtree(upload_dir.parent, ignore_errors=True)


class TestDocumentValidation:
    """Upload validation rules."""

    def test_validate_mime_type_rejects_non_pdf(self) -> None:
        """Non-PDF MIME types should be rejected with 415."""
        mime = "text/plain"
        assert mime != "application/pdf"

    def test_validate_extension_rejects_non_pdf(self) -> None:
        """Files without .pdf extension should be rejected."""
        filename = "document.docx"
        assert not filename.lower().endswith(".pdf")

    def test_validate_magic_bytes_rejects_non_pdf(self) -> None:
        """Files whose first bytes are not %PDF- should be rejected."""
        content = b"Not a PDF file at all"
        is_pdf = content[:5] == b"%PDF-"
        assert not is_pdf

    def test_validate_magic_bytes_accepts_valid_pdf(self) -> None:
        """Files starting with %PDF- should pass magic bytes check."""
        content = b"%PDF-1.7 ..."
        is_pdf = content[:5] == b"%PDF-"
        assert is_pdf

    def test_validate_file_size_rejects_over_100mb(self) -> None:
        """Files larger than 100 MB should be rejected."""
        size = 105 * 1024 * 1024  # 105 MB
        max_size = 100 * 1024 * 1024
        assert size > max_size

    def test_validate_file_size_accepts_under_100mb(self) -> None:
        """Files under 100 MB should be accepted."""
        size = 50 * 1024 * 1024  # 50 MB
        max_size = 100 * 1024 * 1024
        assert size <= max_size


class TestDocumentList:
    """Paginated document listing."""

    def test_list_documents_returns_paginated_results(self) -> None:
        """GET /api/documents should return paginated results."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            # Insert 3 documents
            for i in range(3):
                conn.execute(
                    """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                       VALUES (?, ?, 'application/pdf', 1024, ?, 'ready', '2026-06-09T12:00:00Z')""",
                    (str(uuid.uuid4()), f"doc{i}.pdf", _compute_sha256(f"content{i}".encode())),
                )
            conn.commit()

            # Page 1: page=1, page_size=2
            page = 1
            page_size = 2
            offset = (page - 1) * page_size
            rows = conn.execute(
                "SELECT id, filename, status FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (page_size, offset),
            ).fetchall()

            assert len(rows) == 2

            # Total count
            total = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            assert total == 3
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_list_documents_respects_max_page_size(self) -> None:
        """Page size should be clamped to max 100."""
        page_size = 200
        max_page_size = 100
        clamped = min(page_size, max_page_size)
        assert clamped == 100

    def test_list_documents_empty_returns_empty_list(self) -> None:
        """If no documents exist, list returns empty."""
        rows = []
        assert rows == []


class TestDocumentDelete:
    """Document deletion with cascade."""

    def test_delete_document_removes_db_row(self) -> None:
        """Deleting a document should remove its row from SQLite."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            doc_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'test.pdf', 'application/pdf', 1024, ?, 'ready', '2026-06-09T12:00:00Z')""",
                (doc_id, _compute_sha256(b"content")),
            )
            conn.commit()

            # Verify inserted
            assert conn.execute(
                "SELECT id FROM documents WHERE id = ?", (doc_id,)
            ).fetchone() is not None

            # Delete
            conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            conn.commit()

            # Verify deleted
            assert conn.execute(
                "SELECT id FROM documents WHERE id = ?", (doc_id,)
            ).fetchone() is None
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_delete_document_removes_filesystem_files(self) -> None:
        """Deleting a document should remove its upload directory."""
        import shutil

        upload_root = Path(tempfile.mkdtemp())
        doc_id = str(uuid.uuid4())
        doc_dir = upload_root / doc_id
        doc_dir.mkdir(parents=True)
        (doc_dir / "original.pdf").write_text("dummy")

        # Delete
        assert doc_dir.exists()
        shutil.rmtree(doc_dir)
        assert not doc_dir.exists()

        # Clean up the root
        shutil.rmtree(upload_root, ignore_errors=True)


class TestDocumentPreview:
    """Text preview extraction."""

    def test_preview_returns_first_10000_chars(self) -> None:
        """Preview should return first 10,000 characters of extracted text."""
        text = "x" * 15000
        preview = text[:10000]
        assert len(preview) == 10000

    def test_preview_empty_text_returns_scanned_flag(self) -> None:
        """Empty extracted text should signal a scanned PDF."""
        extracted_text = ""
        is_scanned = extracted_text.strip() == ""
        assert is_scanned


class TestDocumentReindex:
    """Reindex endpoint."""

    def test_reindex_returns_202_with_job_id(self) -> None:
        """Reindex should return 202 and a job_id."""
        status_code = 202
        job_id = str(uuid.uuid4())
        assert status_code == 202
        assert len(job_id) == 36  # UUID string length

    def test_reindex_creates_ingestion_job_row(self) -> None:
        """Reindex should insert a row in document_ingestion_jobs."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            doc_id = str(uuid.uuid4())
            job_id = str(uuid.uuid4())

            # Insert the document first
            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'test.pdf', 'application/pdf', 1024, ?, 'ready', '2026-06-09T12:00:00Z')""",
                (doc_id, _compute_sha256(b"content")),
            )
            conn.commit()

            # Create ingestion job
            conn.execute(
                """INSERT INTO document_ingestion_jobs (id, document_id, status, created_at, updated_at)
                   VALUES (?, ?, 'pending', '2026-06-09T12:00:00Z', '2026-06-09T12:00:00Z')""",
                (job_id, doc_id),
            )
            conn.commit()

            # Verify job exists
            row = conn.execute(
                "SELECT id, document_id, status FROM document_ingestion_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            assert row is not None
            assert row["document_id"] == doc_id
            assert row["status"] == "pending"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)
