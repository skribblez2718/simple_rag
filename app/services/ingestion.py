"""Document ingestion pipeline.

Orchestrates: Load → Split → Embed → Chroma upsert → Status update.

Supports per-type chunking:
- Markdown (md): chunk_size=2000, chunk_overlap=400
- All others (pdf, docx, xlsx, pptx, html, txt, csv): chunk_size=1500, chunk_overlap=300
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.db.schema import get_db_connection
from app.services.deduplication import get_document_file_path, get_file_type

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Per-type chunking configuration
# ---------------------------------------------------------------------------

# Markdown files get larger chunks because formatting carries semantic meaning
MD_CHUNK_SIZE = 2000
MD_CHUNK_OVERLAP = 400

# Default for all other types
DEFAULT_CHUNK_SIZE = 1500
DEFAULT_CHUNK_OVERLAP = 300

MAX_RETRIES = 3
RETRY_DELAY_BASE = 2.0  # seconds, exponential: 2, 4, 8


def _get_chunk_config(filename: str) -> tuple[int, int]:
    """Return (chunk_size, chunk_overlap) based on file type."""
    type_key = get_file_type(filename)
    if type_key == "md":
        return MD_CHUNK_SIZE, MD_CHUNK_OVERLAP
    return DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def run_ingestion(job_id: str, document_id: str) -> None:
    """Run the full ingestion pipeline for a document.

    Steps:
    1. Load text via loader registry
    2. Check for empty text → mark as scanned/error
    3. Split into chunks (per-type sizes)
    4. Embed chunks via OllamaEmbeddings → Chroma upsert
    5. Update document status to 'ready'
    """
    conn = get_db_connection()
    try:
        # Mark job as running
        _set_job_status(conn, job_id, "running")

        # Load document row
        doc = _get_document(conn, document_id)
        if doc is None:
            raise ValueError(f"Document {document_id} not found")

        # Find the file
        file_path = get_document_file_path(document_id)
        if file_path is None or not file_path.exists():
            raise FileNotFoundError(f"No file found for document {document_id}")

        # Step 1: Extract text using loader registry
        from app.loaders import extract_text_from_file
        text = extract_text_from_file(str(file_path))

        # Step 2: Check for empty text
        if not text.strip():
            _mark_empty(conn, document_id, job_id)
            return

        # Step 3: Split into chunks using per-type configuration
        chunk_size, chunk_overlap = _get_chunk_config(doc["filename"])
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
        )
        docs = splitter.create_documents([text])

        # Add metadata to each chunk
        base_meta = {
            "document_id": document_id,
            "filename": doc["filename"],
            "mime_type": doc["mime_type"],
            "sha256": doc["sha256"],
        }
        for i, langchain_doc in enumerate(docs):
            langchain_doc.metadata.update(base_meta)
            langchain_doc.metadata["chunk_index"] = i
            langchain_doc.metadata.setdefault("page", 1)

        # Step 4: Embed and upsert to Chroma
        from chromadb import PersistentClient

        chroma_client = PersistentClient(path="data/chroma")
        collection = chroma_client.get_or_create_collection(
            name="rag_chunks",
            metadata={"hnsw:space": "cosine"},
        )

        # Remove existing chunks for this document (reindex case)
        try:
            existing = collection.get(where={"document_id": document_id})
            if existing and existing.get("ids"):
                collection.delete(ids=existing["ids"])
        except Exception as exc:
            logger.warning("Failed to clean existing chunks: %s", exc)

        # Batch the embeddings and upsert
        batch_size = 50
        total_chunks = len(docs)

        for batch_start in range(0, total_chunks, batch_size):
            batch_end = min(batch_start + batch_size, total_chunks)
            batch = docs[batch_start:batch_end]

            chunk_ids = []
            documents = []
            metadatas = []

            for j, langchain_doc in enumerate(batch):
                idx = batch_start + j
                chunk_ids.append(f"{document_id}_chunk_{idx}")
                documents.append(langchain_doc.page_content)
                metadatas.append(langchain_doc.metadata)

            try:
                # Let Chroma compute embeddings via the collection's
                # embedding function (OllamaEmbeddingFunction for
                # nomic-embed-text). Do NOT pass pre-computed embeddings
                # — Chroma relies on the collection-level embedding
                # function for consistency between store and query.
                collection.add(
                    ids=chunk_ids,
                    documents=documents,
                    metadatas=metadatas,
                )
            except Exception as exc:
                logger.error(
                    "Chroma upsert failed for batch %d/%d: %s",
                    batch_start,
                    total_chunks,
                    exc,
                )
                raise

        # Step 5: Mark document and job as ready
        _set_document_status(conn, document_id, "ready", chunk_count=total_chunks)
        _set_job_status(conn, job_id, "ready")

        logger.info(
            "Ingestion complete for %s (%s): %d chunks indexed (chunk_size=%d, overlap=%d)",
            document_id,
            doc["filename"],
            total_chunks,
            chunk_size,
            chunk_overlap,
        )
    except Exception as exc:
        logger.error("Ingestion failed for %s: %s", document_id, exc, exc_info=True)
        _handle_ingestion_error(conn, job_id, document_id)
        raise
    finally:
        conn.close()


def run_ingestion_with_retry(job_id: str, document_id: str) -> None:
    """Run ingestion with exponential backoff retry (max 3 attempts)."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            run_ingestion(job_id, document_id)
            return
        except Exception as exc:
            logger.warning(
                "Ingestion attempt %d/%d failed for %s: %s",
                attempt,
                MAX_RETRIES,
                document_id,
                exc,
            )
            if attempt < MAX_RETRIES:
                delay = RETRY_DELAY_BASE ** attempt
                time.sleep(delay)
            else:
                # Last attempt failed — mark as error
                conn = get_db_connection()
                try:
                    _set_job_status(conn, job_id, "error", error_message=str(exc))
                    _set_document_status(conn, document_id, "error")
                finally:
                    conn.close()
                raise


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_document(conn, doc_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM documents WHERE id = ?", (doc_id,)
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def _get_embedding_model(conn) -> str:
    """Get the configured embedding model from app_settings."""
    row = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'embedding_model'"
    ).fetchone()
    if row and row["value"]:
        return row["value"]
    # Default: try common embedding models
    return "nomic-embed-text"


def _set_job_status(
    conn,
    job_id: str,
    status: str,
    *,
    error_message: str | None = None,
) -> None:
    now = datetime.now(UTC).isoformat()
    if error_message:
        conn.execute(
            "UPDATE document_ingestion_jobs SET status = ?, error_message = ?, updated_at = ? "
            "WHERE id = ?",
            (status, error_message, now, job_id),
        )
    else:
        conn.execute(
            "UPDATE document_ingestion_jobs SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, job_id),
        )
    conn.commit()


def _set_document_status(
    conn,
    doc_id: str,
    status: str,
    *,
    chunk_count: int = 0,
) -> None:
    conn.execute(
        "UPDATE documents SET status = ?, chunk_count = ? WHERE id = ?",
        (status, chunk_count, doc_id),
    )
    conn.commit()


def _mark_empty(conn, doc_id: str, job_id: str) -> None:
    """Mark a document as empty/scanned (no extractable text)."""
    conn.execute(
        "UPDATE documents SET is_scanned = 1, status = 'error', "
        "error_message = 'This document appears to contain no extractable text.' "
        "WHERE id = ?",
        (doc_id,),
    )
    _set_job_status(
        conn,
        job_id,
        "error",
        error_message="Document contains no extractable text.",
    )
    conn.commit()
    logger.info("Document %s marked as empty/no-text", doc_id)


def _handle_ingestion_error(conn, job_id: str, doc_id: str) -> None:
    """Handle ingestion error: update job and document status."""
    now = datetime.now(UTC).isoformat()

    # Get current retry count
    row = conn.execute(
        "SELECT retry_count FROM document_ingestion_jobs WHERE id = ?",
        (job_id,),
    ).fetchone()

    retry_count = (row["retry_count"] if row else 0) + 1

    if retry_count >= MAX_RETRIES:
        _set_job_status(
            conn,
            job_id,
            "error",
            error_message="Max retries exceeded.",
        )
        _set_document_status(conn, doc_id, "error")
    else:
        conn.execute(
            "UPDATE document_ingestion_jobs SET retry_count = ?, updated_at = ? WHERE id = ?",
            (retry_count, now, job_id),
        )
        conn.commit()
