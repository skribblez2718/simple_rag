"""Document REST API.

Endpoints:
- POST   /api/documents          — upload a PDF
- GET    /api/documents          — paginated list
- GET    /api/documents/{id}     — single document
- DELETE /api/documents/{id}     — delete document
- GET    /api/documents/{id}/preview — text preview (first 10k chars)
- POST   /api/documents/{id}/reindex — trigger reindexing
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, File, Query, UploadFile
from fastapi.responses import JSONResponse

from app.core.errors import AppError
from app.db.schema import get_db_connection
from app.services.deduplication import (
    check_duplicate,
    compute_sha256,
    delete_document_files,
    save_upload_file,
    validate_document_id,
    validate_file_upload,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/documents", tags=["documents"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _row_to_doc(row) -> dict:
    """Convert a sqlite3.Row to a document response dict."""
    # sqlite3.Row supports both index and key access, but not .get()
    row_dict = dict(row)
    return {
        "id": row_dict["id"],
        "filename": row_dict["filename"],
        "mime_type": row_dict["mime_type"],
        "size_bytes": row_dict["size_bytes"],
        "sha256": row_dict["sha256"],
        "status": row_dict["status"],
        "chunk_count": row_dict["chunk_count"],
        "is_scanned": bool(row_dict.get("is_scanned", False)),
        "error_message": row_dict.get("error_message"),
        "created_at": row_dict["created_at"],
    }


def _now_iso() -> str:
    """Return current UTC timestamp as ISO 8601 string."""
    return datetime.now(UTC).isoformat()


# ---------------------------------------------------------------------------
# POST /api/documents — upload
# ---------------------------------------------------------------------------


@router.post("", status_code=201)
async def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    """Upload a document (PDF, DOCX, XLSX, PPTX, TXT, MD, HTML, CSV).

    Validates MIME type, extension, magic bytes, and size (≤100 MB).
    Checks SHA-256 for duplicates. Saves to data/uploads/{uuid}/original{ext}.
    Creates database row with status='pending', then auto-triggers ingestion
    as a background task.
    """
    # Read file content once
    file_bytes = await file.read()
    file_size = len(file_bytes)

    # Validate
    content_type = file.content_type or ""
    filename = file.filename or ""

    type_key = validate_file_upload(
        filename=filename,
        content_type=content_type,
        file_content=file_bytes,
        file_size=file_size,
    )

    # Determine file extension for storage
    import os
    file_ext = os.path.splitext(filename.lower())[1] or ".bin"

    # Map to MIME type for storage
    from app.services.deduplication import SUPPORTED_TYPES
    type_config = SUPPORTED_TYPES.get(type_key, {})
    stored_mime = type_config.get("mime_types", [content_type])[0]

    # Compute hash and check for duplicate
    sha256_hash = compute_sha256(file_bytes)
    conn = get_db_connection()
    try:
        existing = check_duplicate(conn, sha256_hash)
        if existing is not None:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "DOCUMENT_DUPLICATE",
                        "message": "This file has already been uploaded.",
                    },
                    "document": existing,
                },
            )

        # All good — persist
        doc_id = str(uuid.uuid4())
        now = _now_iso()
        size_bytes = file_size

        # Save file to filesystem
        save_upload_file(doc_id, file_bytes, file_ext=file_ext)

        # Insert document row
        conn.execute(
            """INSERT INTO documents
               (id, filename, mime_type, size_bytes, sha256, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (doc_id, filename, stored_mime, size_bytes, sha256_hash, now),
        )

        # Auto-create ingestion job
        job_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO document_ingestion_jobs
               (id, document_id, status, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?)""",
            (job_id, doc_id, now, now),
        )
        conn.commit()

        # Fetch back the inserted row
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()

        # Schedule background ingestion
        background_tasks.add_task(_run_ingestion_in_background, job_id, doc_id)

        return _row_to_doc(row)
    except AppError:
        raise
    except Exception as exc:
        logger.error("Document upload failed: %s", exc, exc_info=True)
        raise AppError(
            code="INTERNAL_ERROR",
            message="An unexpected error occurred.",
            status_code=500,
        )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/documents — paginated list
# ---------------------------------------------------------------------------


@router.get("")
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """List documents with pagination.

    page: 1-based page number (default: 1)
    page_size: items per page (default: 20, max: 100)
    """
    # Clamp page_size
    page_size = min(page_size, 100)
    offset = (page - 1) * page_size

    conn = get_db_connection()
    try:
        # Total count
        total_row = conn.execute("SELECT COUNT(*) FROM documents").fetchone()
        total = total_row[0] if total_row else 0

        # Paginated query
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (page_size, offset),
        ).fetchall()

        items = [_row_to_doc(row) for row in rows]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/documents/{id} — single document
# ---------------------------------------------------------------------------


@router.get("/{document_id}")
async def get_document(document_id: str):
    """Get a single document by ID.

    Validates that document_id is a valid UUID.
    """
    valid_id = validate_document_id(document_id)

    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (str(valid_id),)
        ).fetchone()

        if row is None:
            raise AppError(code="DOCUMENT_NOT_FOUND", status_code=404)

        return _row_to_doc(row)
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DELETE /api/documents/{id} — delete
# ---------------------------------------------------------------------------


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: str):
    """Delete a document and all associated resources.

    Cascades to:
    - Filesystem (data/uploads/{id}/)
    - Chroma chunks (stub — wired in Phase 3)
    - Database row (cascades to ingestion jobs)
    """
    valid_id = validate_document_id(document_id)
    doc_id = str(valid_id)

    conn = get_db_connection()
    try:
        # Verify document exists
        row = conn.execute(
            "SELECT id FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()

        if row is None:
            raise AppError(code="DOCUMENT_NOT_FOUND", status_code=404)

        # Delete from DB (cascade will handle ingestion_jobs, conversation_documents)
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()

        # Delete from filesystem
        delete_document_files(doc_id)

        # Chroma cleanup stub — will be wired in Phase 3
        return None
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# GET /api/documents/{id}/preview — text preview
# ---------------------------------------------------------------------------


@router.get("/{document_id}/preview")
async def preview_document(document_id: str):
    """Return the first 10,000 characters of extracted PDF text.

    If no text can be extracted (scanned PDF), returns an empty string
    with is_scanned=True and updates the document status.
    """
    valid_id = validate_document_id(document_id)
    doc_id = str(valid_id)

    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()

        if row is None:
            raise AppError(code="DOCUMENT_NOT_FOUND", status_code=404)

        # Try to extract text based on file type
        from app.services.deduplication import get_document_file_path

        file_path = get_document_file_path(doc_id)
        extracted_text = ""
        is_scanned = False

        if file_path and file_path.exists():
            try:
                from app.loaders import extract_text_from_file
                extracted_text = extract_text_from_file(str(file_path))
            except Exception as exc:
                logger.warning("Text extraction failed for %s: %s", doc_id, exc)

        # Truncate to 10,000 chars
        preview_text = extracted_text[:10000]
        is_scanned = extracted_text.strip() == ""

        # Update the document's is_scanned flag if needed
        row_dict = dict(row)
        if is_scanned and not bool(row_dict.get("is_scanned", False)):
            conn.execute(
                "UPDATE documents SET is_scanned = 1 WHERE id = ?",
                (doc_id,),
            )
            conn.commit()

        return {
            "document_id": doc_id,
            "filename": row["filename"],
            "text": preview_text,
            "is_scanned": is_scanned,
            "text_length": len(extracted_text),
        }
    except AppError:
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Background ingestion helper
# ---------------------------------------------------------------------------


def _run_ingestion_in_background(job_id: str, document_id: str) -> None:
    """Run ingestion in a background task, swallowing errors to avoid
    killing the FastAPI worker.

    Errors are logged and the job/document statuses are updated via the
    ingestion service's error-handling path.
    """
    try:
        from app.services.ingestion import run_ingestion_with_retry

        run_ingestion_with_retry(job_id, document_id)
    except Exception as exc:
        logger.error(
            "Background ingestion failed for document %s (job %s): %s",
            document_id,
            job_id,
            exc,
            exc_info=True,
        )


# ---------------------------------------------------------------------------
# POST /api/documents/{id}/reindex — trigger reindexing
# ---------------------------------------------------------------------------


@router.post("/{document_id}/reindex", status_code=202)
async def reindex_document(document_id: str):
    """Trigger reindexing of a document.

    Creates an ingestion job and returns 202 with the job_id.
    The actual ingestion runs asynchronously (Phase 3).
    """
    valid_id = validate_document_id(document_id)
    doc_id = str(valid_id)

    conn = get_db_connection()
    try:
        # Verify document exists
        row = conn.execute(
            "SELECT id, status FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()

        if row is None:
            raise AppError(code="DOCUMENT_NOT_FOUND", status_code=404)

        job_id = str(uuid.uuid4())
        now = _now_iso()

        # Create ingestion job
        conn.execute(
            """INSERT INTO document_ingestion_jobs
               (id, document_id, status, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?)""",
            (job_id, doc_id, now, now),
        )

        # Update document status
        conn.execute(
            "UPDATE documents SET status = 'pending' WHERE id = ?",
            (doc_id,),
        )
        conn.commit()

        return {
            "job_id": job_id,
            "document_id": doc_id,
            "status": "pending",
        }
    except AppError:
        raise
    finally:
        conn.close()
