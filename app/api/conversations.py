"""Conversation REST API.

Endpoints:
- POST   /api/conversations                    — create conversation
- GET    /api/conversations                    — paginated list
- GET    /api/conversations/{id}               — single conversation with messages
- PATCH  /api/conversations/{id}               — rename, change model
- DELETE /api/conversations/{id}               — delete conversation
- POST   /api/conversations/{id}/documents     — link document
- DELETE /api/conversations/{id}/documents/{did} — unlink document
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.errors import AppError
from app.db.schema import get_db_connection

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _row_to_conv(row) -> dict:
    d = dict(row)
    return {
        "id": d["id"],
        "title": d["title"],
        "selected_model": d["selected_model"],
        "created_at": d["created_at"],
        "updated_at": d["updated_at"],
    }


def _row_to_msg(row) -> dict:
    d = dict(row)
    return {
        "id": d["id"],
        "role": d["role"],
        "content": d["content"],
        "citations_json": d.get("citations_json", "[]"),
        "created_at": d["created_at"],
    }


def _get_conversation(conn, conv_id: str):
    row = conn.execute(
        "SELECT * FROM conversations WHERE id = ?", (conv_id,)
    ).fetchone()
    if row is None:
        raise AppError(code="CONVERSATION_NOT_FOUND", status_code=404)
    return _row_to_conv(row)


# ---------------------------------------------------------------------------
# POST /api/conversations — create
# ---------------------------------------------------------------------------


@router.post("", status_code=201)
async def create_conversation(body: dict | None = None):
    """Create a new conversation.

    Accepts optional body: {"title": "...", "selected_model": "..."}.
    Uses last_used_model from app_settings as default model when not provided.
    """
    conn = get_db_connection()
    try:
        # Get default model from settings
        model_row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'last_used_model'"
        ).fetchone()
        default_model = model_row["value"] if model_row and model_row["value"] else ""

        # Extract optional title and model from body
        body = body or {}
        title = body.get("title", "New Conversation")
        selected_model = body.get("selected_model", default_model)

        conv_id = str(uuid.uuid4())
        now = _now_iso()

        conn.execute(
            """INSERT INTO conversations (id, title, selected_model, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (conv_id, title, selected_model, now, now),
        )
        conn.commit()

        return _get_conversation(conn, conv_id)
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/conversations — list
# ---------------------------------------------------------------------------


@router.get("")
async def list_conversations(
    page: int = 1,
    page_size: int = 20,
):
    """List conversations sorted by updated_at DESC."""
    page_size = min(max(page_size, 1), 100)
    offset = max((page - 1) * page_size, 0)

    conn = get_db_connection()
    try:
        total = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]

        rows = conn.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (page_size, offset),
        ).fetchall()

        return {
            "items": [_row_to_conv(row) for row in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/conversations/{id} — single conversation
# ---------------------------------------------------------------------------


@router.get("/{conversation_id}")
async def get_conversation(conversation_id: str):
    """Get a conversation with its messages and linked documents."""
    conn = get_db_connection()
    try:
        conv = _get_conversation(conn, conversation_id)

        # Get messages
        msg_rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
            (conversation_id,),
        ).fetchall()
        conv["messages"] = [_row_to_msg(row) for row in msg_rows]

        # Get linked documents
        doc_rows = conn.execute(
            """SELECT d.id, d.filename, d.status, d.chunk_count
               FROM documents d
               JOIN conversation_documents cd ON d.id = cd.document_id
               WHERE cd.conversation_id = ?""",
            (conversation_id,),
        ).fetchall()
        conv["documents"] = [dict(row) for row in doc_rows]

        return conv
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# PATCH /api/conversations/{id} — rename / change model
# ---------------------------------------------------------------------------


@router.patch("/{conversation_id}")
async def update_conversation(conversation_id: str, body: dict):
    """Update conversation title and/or selected_model."""
    conn = get_db_connection()
    try:
        # Verify exists
        _get_conversation(conn, conversation_id)

        now = _now_iso()

        if "title" in body:
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (body["title"], now, conversation_id),
            )
        if "selected_model" in body:
            conn.execute(
                "UPDATE conversations SET selected_model = ?, updated_at = ? WHERE id = ?",
                (body["selected_model"], now, conversation_id),
            )
        conn.commit()

        return _get_conversation(conn, conversation_id)
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DELETE /api/conversations/{id} — delete
# ---------------------------------------------------------------------------


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str):
    """Delete a conversation (cascades to messages and conversation_documents)."""
    conn = get_db_connection()
    try:
        _get_conversation(conn, conversation_id)

        conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        conn.commit()
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# POST /api/conversations/{id}/documents — link document
# ---------------------------------------------------------------------------


@router.post("/{conversation_id}/documents")
async def add_document_to_conversation(conversation_id: str, body: dict):
    """Link a document to this conversation."""
    document_id = body.get("document_id", "")
    if not document_id:
        raise AppError(code="INTERNAL_ERROR", message="document_id is required.", status_code=400)

    conn = get_db_connection()
    try:
        _get_conversation(conn, conversation_id)

        # Verify document exists
        doc = conn.execute(
            "SELECT id FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if doc is None:
            raise AppError(code="DOCUMENT_NOT_FOUND", status_code=404)

        # Upsert link (ignore duplicate)
        conn.execute(
            """INSERT OR IGNORE INTO conversation_documents (conversation_id, document_id)
               VALUES (?, ?)""",
            (conversation_id, document_id),
        )
        conn.commit()

        # Return updated conversation
        return await get_conversation(conversation_id)
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DELETE /api/conversations/{id}/documents/{did} — unlink document
# ---------------------------------------------------------------------------


@router.delete("/{conversation_id}/documents/{document_id}")
async def remove_document_from_conversation(conversation_id: str, document_id: str):
    """Unlink a document from this conversation."""
    conn = get_db_connection()
    try:
        _get_conversation(conn, conversation_id)

        conn.execute(
            "DELETE FROM conversation_documents WHERE conversation_id = ? AND document_id = ?",
            (conversation_id, document_id),
        )
        conn.commit()

        return await get_conversation(conversation_id)
    except AppError:
        raise
    finally:
        conn.close()
