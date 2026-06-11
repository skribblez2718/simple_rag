"""Unit tests for SHA-256 document deduplication logic."""

# ruff: noqa: E501

from __future__ import annotations

import hashlib
import tempfile
import uuid
from pathlib import Path


class TestSHA256Dedup:
    """SHA-256 based deduplication."""

    def test_identical_content_produces_same_hash(self) -> None:
        """Same content should produce the same SHA-256 hash."""
        content = b"%PDF-1.4 This is a test PDF file."
        hash1 = hashlib.sha256(content).hexdigest()
        hash2 = hashlib.sha256(content).hexdigest()
        assert hash1 == hash2

    def test_different_content_produces_different_hash(self) -> None:
        """Different content should produce different SHA-256 hashes."""
        hash1 = hashlib.sha256(b"%PDF-1.4 Content A").hexdigest()
        hash2 = hashlib.sha256(b"%PDF-1.4 Content B").hexdigest()
        assert hash1 != hash2

    def test_dedup_check_finds_existing_document(self) -> None:
        """If a document with the same SHA-256 already exists, it should be found."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            doc_id = str(uuid.uuid4())
            sha = hashlib.sha256(b"unique pdf content").hexdigest()

            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'existing.pdf', 'application/pdf', 1024, ?, 'ready', '2026-06-09T12:00:00Z')""",
                (doc_id, sha),
            )
            conn.commit()

            # Check for dedup
            existing = conn.execute(
                "SELECT id, filename, status FROM documents WHERE sha256 = ?",
                (sha,),
            ).fetchone()

            assert existing is not None
            assert existing["id"] == doc_id
            assert existing["filename"] == "existing.pdf"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_dedup_check_returns_none_for_new_content(self) -> None:
        """New content hash should not match any existing document."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            # Insert a document
            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'existing.pdf', 'application/pdf', 1024, ?, 'ready', '2026-06-09T12:00:00Z')""",
                (str(uuid.uuid4()), hashlib.sha256(b"existing").hexdigest()),
            )
            conn.commit()

            # Query for a different hash
            new_sha = hashlib.sha256(b"completely new").hexdigest()
            result = conn.execute(
                "SELECT id FROM documents WHERE sha256 = ?", (new_sha,)
            ).fetchone()

            assert result is None
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)
