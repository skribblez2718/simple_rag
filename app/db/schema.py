"""SQLite database connection and schema initialization."""

# ruff: noqa: E501  # SQL strings have long lines

from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sqlite" / "simple_rag.db"


def get_db_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Return a new SQLite connection with WAL mode and FK enforcement."""
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_schema(db_path: Path | None = None) -> None:
    """Create all application tables if they don't exist."""
    conn = get_db_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


SCHEMA_SQL = """
    CREATE TABLE IF NOT EXISTS app_settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    INSERT OR IGNORE INTO app_settings (key, value)
    VALUES ('system_prompt', 'You are a helpful research assistant. Answer questions based on the provided document excerpts. Always cite your sources explicitly. If the provided documents do not contain the information needed to answer, state that clearly.'),
           ('theme', 'system'),
           ('last_used_model', ''),
           ('embedding_model', '');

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
"""
