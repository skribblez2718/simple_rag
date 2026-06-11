"""Unit tests for conversation CRUD business logic."""

# ruff: noqa: E501

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path


class TestConversationCreate:
    """Conversation creation logic."""

    def test_create_conversation_inserts_row_with_correct_fields(self) -> None:
        """Creating a conversation should insert a row with all required fields."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema

            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"

            conn.execute(
                """INSERT INTO conversations (id, title, selected_model, created_at, updated_at)
                   VALUES (?, 'New Conversation', 'llama3.1:8b', ?, ?)""",
                (conv_id, now, now),
            )
            conn.commit()

            row = conn.execute(
                "SELECT id, title, selected_model, created_at, updated_at FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()

            assert row is not None
            assert row["id"] == conv_id
            assert row["title"] == "New Conversation"
            assert row["selected_model"] == "llama3.1:8b"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_create_conversation_defaults_title(self) -> None:
        """Default title should be 'New Conversation'."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"

            # Use DEFAULT for title
            conn.execute(
                "INSERT INTO conversations (id, selected_model, created_at, updated_at) VALUES (?, '', ?, ?)",
                (conv_id, now, now),
            )
            conn.commit()

            row = conn.execute(
                "SELECT title FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            assert row["title"] == "New Conversation"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)


class TestConversationList:
    """Paginated conversation listing."""

    def test_list_conversations_sorted_by_last_message(self) -> None:
        """Conversations should be sorted by updated_at DESC (last message)."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            # Insert two conversations with different updated_at
            old_id = str(uuid.uuid4())
            new_id = str(uuid.uuid4())

            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'Old', '', '2026-06-01T00:00:00Z', '2026-06-01T00:00:00Z')",
                (old_id,),
            )
            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'New', '', '2026-06-09T00:00:00Z', '2026-06-09T00:00:00Z')",
                (new_id,),
            )
            conn.commit()

            rows = conn.execute(
                "SELECT id, title FROM conversations ORDER BY updated_at DESC"
            ).fetchall()

            assert len(rows) == 2
            assert rows[0]["id"] == new_id  # Newer should be first
            assert rows[1]["id"] == old_id
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_list_conversations_empty_returns_empty(self) -> None:
        """Empty list should return empty result."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            rows = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()
            assert rows[0] == 0
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)


class TestConversationMessages:
    """Message persistence within conversations."""

    def test_insert_message_links_to_conversation(self) -> None:
        """A message should be linked to its conversation."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"
            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'Test', '', ?, ?)",
                (conv_id, now, now),
            )
            conn.commit()

            # Insert a user message
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, 'user', 'Hello', ?)",
                (conv_id, now),
            )
            conn.commit()

            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ?",
                (conv_id,),
            ).fetchall()

            assert len(rows) == 1
            assert rows[0]["role"] == "user"
            assert rows[0]["content"] == "Hello"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_cascade_delete_removes_messages(self) -> None:
        """Deleting a conversation should cascade to messages."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"
            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'Test', '', ?, ?)",
                (conv_id, now, now),
            )
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, 'user', 'Hi', ?)",
                (conv_id, now),
            )
            conn.commit()

            # Delete conversation
            conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            conn.commit()

            # Messages should be cascade-deleted
            count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
            assert count[0] == 0
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)


class TestConversationDocuments:
    """Conversation-document scoping join table."""

    def test_link_document_to_conversation(self) -> None:
        """Should be able to link a document to a conversation."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            doc_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"

            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'Test', '', ?, ?)",
                (conv_id, now, now),
            )
            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'doc.pdf', 'application/pdf', 1024, 'abc', 'ready', ?)""",
                (doc_id, now),
            )
            conn.commit()

            # Link
            conn.execute(
                "INSERT INTO conversation_documents (conversation_id, document_id) VALUES (?, ?)",
                (conv_id, doc_id),
            )
            conn.commit()

            # Verify
            row = conn.execute(
                "SELECT document_id FROM conversation_documents WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
            assert row is not None
            assert row["document_id"] == doc_id
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_unlink_document_from_conversation(self) -> None:
        """Should be able to unlink a document from a conversation."""
        from app.db.schema import get_db_connection

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = Path(tmp.name)

        try:
            from app.db.schema import init_schema
            init_schema(db_path)
            conn = get_db_connection(db_path)

            conv_id = str(uuid.uuid4())
            doc_id = str(uuid.uuid4())
            now = "2026-06-09T12:00:00Z"

            conn.execute(
                "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
                "VALUES (?, 'Test', '', ?, ?)",
                (conv_id, now, now),
            )
            conn.execute(
                """INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at)
                   VALUES (?, 'doc.pdf', 'application/pdf', 1024, 'abc', 'ready', ?)""",
                (doc_id, now),
            )
            conn.execute(
                "INSERT INTO conversation_documents (conversation_id, document_id) VALUES (?, ?)",
                (conv_id, doc_id),
            )
            conn.commit()

            # Unlink
            conn.execute(
                "DELETE FROM conversation_documents WHERE conversation_id = ? AND document_id = ?",
                (conv_id, doc_id),
            )
            conn.commit()

            # Verify removed
            row = conn.execute(
                "SELECT document_id FROM conversation_documents WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
            assert row is None
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)
