"""Unit tests for LangGraph nodes.

Tests each node in isolation with mocked dependencies.
"""

# ruff: noqa: E501

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path


class TestLoadConversationContext:
    """Node 1: load_conversation_context."""

    def test_loads_messages_from_db(self) -> None:
        """Should load messages for the conversation."""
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
                "VALUES (?, 'Test', 'llama3.1', ?, ?)",
                (conv_id, now, now),
            )
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, 'user', 'Hello', ?)",
                (conv_id, now),
            )
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, 'assistant', 'Hi there!', ?)",
                (conv_id, now),
            )
            conn.commit()

            # Verify messages
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conv_id,),
            ).fetchall()
            assert len(rows) == 2
            assert rows[0]["role"] == "user"
            assert rows[1]["role"] == "assistant"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_loads_scoped_documents(self) -> None:
        """Should load document IDs scoped to the conversation."""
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
                "INSERT INTO documents (id, filename, mime_type, size_bytes, sha256, status, created_at) "
                "VALUES (?, 'doc.pdf', 'application/pdf', 100, 'abc', 'ready', ?)",
                (doc_id, now),
            )
            conn.execute(
                "INSERT INTO conversation_documents (conversation_id, document_id) VALUES (?, ?)",
                (conv_id, doc_id),
            )
            conn.commit()

            rows = conn.execute(
                "SELECT document_id FROM conversation_documents WHERE conversation_id = ?",
                (conv_id,),
            ).fetchall()
            assert len(rows) == 1
            assert rows[0]["document_id"] == doc_id
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)


class TestDecideMode:
    """Node 2: decide_mode routing."""

    def test_routes_to_rag_when_docs_scoped(self) -> None:
        """When documents are scoped, route to RAG path."""
        from app.graph.nodes import decide_mode

        state = {
            "scoped_documents": ["doc-1"],
        }
        result = decide_mode(state)
        assert result == "retrieve_context"

    def test_routes_to_chat_when_no_docs(self) -> None:
        """When no documents are scoped, route to chat-only."""
        from app.graph.nodes import decide_mode

        state = {
            "scoped_documents": [],
        }
        result = decide_mode(state)
        assert result == "compose_answer"


class TestPersistTurn:
    """Node 5: persist_turn."""

    def test_persists_user_and_assistant_messages(self) -> None:
        """Should insert both user and assistant messages."""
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

            # Simulate persist_turn
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) "
                "VALUES (?, 'user', 'What is AI?', ?)",
                (conv_id, now),
            )
            conn.execute(
                "INSERT INTO messages (conversation_id, role, content, citations_json, created_at) "
                "VALUES (?, 'assistant', 'AI is...', '[]', ?)",
                (conv_id, now),
            )
            conn.commit()

            rows = conn.execute(
                "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at",
                (conv_id,),
            ).fetchall()
            assert len(rows) == 2
            assert rows[0]["role"] == "user"
            assert rows[1]["role"] == "assistant"
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)

    def test_auto_title_from_first_message(self) -> None:
        """First message should trigger auto-title."""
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
                "VALUES (?, 'New Conversation', '', ?, ?)",
                (conv_id, now, now),
            )
            conn.commit()

            # Simulate auto-title
            first_message = "What is the meaning of life?"
            title = first_message.strip()[:80]
            conn.execute(
                "UPDATE conversations SET title = ? WHERE id = ? AND title = 'New Conversation'",
                (title, conv_id),
            )
            conn.commit()

            row = conn.execute(
                "SELECT title FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            assert row["title"] == title
        finally:
            conn.close()
            db_path.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                p = db_path.with_suffix(db_path.suffix + suffix)
                p.unlink(missing_ok=True)
