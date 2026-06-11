"""Unit tests for SQLite database initialization with WAL mode."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest


class TestDatabaseInitialization:
    """Tests for SQLite database connection and WAL mode setup."""

    @pytest.fixture
    def db_path(self, tmp_path: Path) -> Path:
        """Temporary database path for isolation."""
        return tmp_path / "test_simple_rag.db"

    @pytest.fixture
    def db_conn(self, db_path: Path) -> sqlite3.Connection:
        """Create a new WAL-mode connection."""
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def test_connection_creates_db_file(self, db_path: Path, db_conn: sqlite3.Connection) -> None:
        """A new connection should create the database file on disk."""
        db_conn.close()
        assert db_path.exists()

    def test_wal_mode_enabled(self, db_conn: sqlite3.Connection) -> None:
        """Connection should have WAL journal mode enabled."""
        row = db_conn.execute("PRAGMA journal_mode").fetchone()
        assert row[0].upper() == "WAL"

    def test_foreign_keys_enabled(self, db_conn: sqlite3.Connection) -> None:
        """Foreign key enforcement should be enabled."""
        row = db_conn.execute("PRAGMA foreign_keys").fetchone()
        assert row[0] == 1

    def test_row_factory_is_row(self, db_conn: sqlite3.Connection) -> None:
        """Row factory should be sqlite3.Row for dict-like access."""
        db_conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY, name TEXT)")
        db_conn.execute("INSERT INTO test (name) VALUES (?)", ("hello",))
        row = db_conn.execute("SELECT * FROM test WHERE name = ?", ("hello",)).fetchone()
        assert row is not None
        assert row["name"] == "hello"

    def test_parameterized_query_prevents_injection(self, db_conn: sqlite3.Connection) -> None:
        """Parameterized queries should treat input as data, not SQL."""
        db_conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY, name TEXT)")
        db_conn.execute("INSERT INTO test (name) VALUES (?)", ("normal",))
        # This string, if interpolated, would cause SQL injection
        malicious = "'; DROP TABLE test; --"
        db_conn.execute("INSERT INTO test (name) VALUES (?)", (malicious,))
        rows = db_conn.execute("SELECT * FROM test").fetchall()
        # Both rows should exist — the table was NOT dropped
        assert len(rows) == 2
        assert rows[1]["name"] == malicious


class TestDatabaseSchema:
    """Tests for the application schema creation."""

    @pytest.fixture
    def db_path(self, tmp_path: Path) -> Path:
        return tmp_path / "test_schema.db"

    def test_schema_creates_tables(self, db_path: Path) -> None:
        """Schema initialization should create all required tables."""
        # Simulating what app/db/schema.py will do
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id              TEXT PRIMARY KEY,
                title           TEXT NOT NULL DEFAULT 'New Conversation',
                selected_model  TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role            TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content         TEXT NOT NULL,
                citations_json  TEXT NOT NULL DEFAULT '[]',
                created_at      TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conv
                ON messages(conversation_id);

            CREATE TABLE IF NOT EXISTS documents (
                id              TEXT PRIMARY KEY,
                filename        TEXT NOT NULL,
                mime_type       TEXT NOT NULL,
                size_bytes      INTEGER NOT NULL,
                sha256          TEXT NOT NULL UNIQUE,
                status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'indexing', 'ready', 'error')),
                chunk_count     INTEGER NOT NULL DEFAULT 0,
                error_message   TEXT,
                is_scanned      INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS document_ingestion_jobs (
                id              TEXT PRIMARY KEY,
                document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'running', 'ready', 'error')),
                error_message   TEXT,
                retry_count     INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversation_documents (
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                document_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                PRIMARY KEY (conversation_id, document_id)
            );
        """)
        conn.commit()

        # Verify tables exist
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = [t["name"] for t in tables]
        expected = [
            "app_settings",
            "conversation_documents",
            "conversations",
            "document_ingestion_jobs",
            "documents",
            "messages",
        ]
        for expected_table in expected:
            assert expected_table in table_names, f"Table {expected_table} not found"

        conn.close()

    def test_foreign_key_cascade(self, db_path: Path) -> None:
        """Deleting a conversation should cascade-delete its messages."""
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY, title TEXT NOT NULL,
                selected_model TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL, citations_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
        """)

        conn.execute(
            "INSERT INTO conversations (id, title, selected_model, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("conv-1", "Test", "llama3.1:8b", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            ("conv-1", "user", "Hello", "2026-01-01T00:00:00Z"),
        )
        conn.commit()

        # Verify message exists
        count = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]
        assert count == 1

        # Delete conversation
        conn.execute("DELETE FROM conversations WHERE id = ?", ("conv-1",))
        conn.commit()

        # Message should be cascade-deleted
        count = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]
        assert count == 0

        conn.close()
