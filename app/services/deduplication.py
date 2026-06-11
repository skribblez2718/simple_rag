"""Document validation and deduplication service.

Handles:
- MIME type, file extension, and magic-byte validation for 8 file types
- SHA-256 deduplication
- File size enforcement
- Secure filesystem path construction

Supported file types:
- PDF: application/pdf, %PDF- magic bytes
- DOCX: application/vnd.openxmlformats-officedocument.wordprocessingml.document, PK magic
- XLSX: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, PK magic
- PPTX: application/vnd.openxmlformats-officedocument.presentationml.presentation, PK magic
- TXT: text/plain
- MD: text/markdown or text/plain
- HTML: text/html
- CSV: text/csv

Legacy formats (.doc, .xls, .ppt) are explicitly rejected with 415.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from pathlib import Path

from app.core.errors import AppError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB
UPLOAD_BASE = Path(
    __file__
).resolve().parent.parent.parent / "data" / "uploads"

# ---------------------------------------------------------------------------
# File-type registry
# ---------------------------------------------------------------------------

# Each entry: (extension, mime_types, magic_bytes_check, display_name)
# magic_bytes_check is a callable(bytes) -> bool or None (skip check)
SUPPORTED_TYPES: dict[str, dict] = {
    "pdf": {
        "extensions": [".pdf"],
        "mime_types": ["application/pdf"],
        "magic_check": lambda b: len(b) >= 5 and b[:5] == b"%PDF-",
        "display_name": "PDF",
    },
    "docx": {
        "extensions": [".docx"],
        "mime_types": [
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/octet-stream",
        ],
        "magic_check": lambda b: len(b) >= 4 and b[:4] == b"PK\x03\x04",
        "display_name": "DOCX",
    },
    "xlsx": {
        "extensions": [".xlsx"],
        "mime_types": [
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
        ],
        "magic_check": lambda b: len(b) >= 4 and b[:4] == b"PK\x03\x04",
        "display_name": "XLSX",
    },
    "pptx": {
        "extensions": [".pptx"],
        "mime_types": [
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/octet-stream",
        ],
        "magic_check": lambda b: len(b) >= 4 and b[:4] == b"PK\x03\x04",
        "display_name": "PPTX",
    },
    "txt": {
        "extensions": [".txt"],
        "mime_types": ["text/plain"],
        "magic_check": None,  # No magic bytes for text files
        "display_name": "Text",
    },
    "md": {
        "extensions": [".md"],
        "mime_types": ["text/markdown", "text/plain"],
        "magic_check": None,
        "display_name": "Markdown",
    },
    "html": {
        "extensions": [".html", ".htm"],
        "mime_types": ["text/html"],
        "magic_check": None,
        "display_name": "HTML",
    },
    "csv": {
        "extensions": [".csv"],
        "mime_types": ["text/csv", "text/plain"],
        "magic_check": None,
        "display_name": "CSV",
    },
}

# Legacy binary formats that are explicitly rejected
LEGACY_FORMATS = {
    ".doc": "Legacy Microsoft Word (.doc) files are not supported. Please convert to .docx.",
    ".xls": "Legacy Microsoft Excel (.xls) files are not supported. Please convert to .xlsx.",
    ".ppt": "Legacy Microsoft PowerPoint (.ppt) files are not supported. Please convert to .pptx.",
}

# Map extensions to their type key
EXTENSION_TO_TYPE: dict[str, str] = {}
for type_key, info in SUPPORTED_TYPES.items():
    for ext in info["extensions"]:
        EXTENSION_TO_TYPE[ext] = type_key


def get_file_type(filename: str) -> str | None:
    """Determine the file type from the filename extension.

    Returns the type key (pdf, docx, etc.) or None if unsupported.
    """
    lower = filename.lower()
    for ext, type_key in sorted(EXTENSION_TO_TYPE.items(), key=lambda x: -len(x[0])):
        if lower.endswith(ext):
            return type_key
    return None


def get_type_config(type_key: str) -> dict | None:
    """Return the configuration dict for a given type key."""
    return SUPPORTED_TYPES.get(type_key)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_file_upload(
    *,
    filename: str,
    content_type: str,
    file_content: bytes,
    file_size: int,
) -> str:
    """Validate a file upload, returning the type_key on success.

    Checks performed:
    - File extension is supported
    - Legacy formats (.doc, .xls, .ppt) are rejected
    - MIME type matches expected type
    - Magic bytes validate (where applicable)
    - File size ≤ 100 MB

    Raises AppError on any validation failure.
    """
    # Check for legacy formats FIRST
    lower = filename.lower()
    for legacy_ext, message in LEGACY_FORMATS.items():
        if lower.endswith(legacy_ext) and not lower.endswith(legacy_ext + "x"):
            raise AppError(
                code="INVALID_FILE_TYPE",
                message=message,
                status_code=415,
            )

    # Determine file type
    type_key = get_file_type(filename)
    if type_key is None:
        raise AppError(
            code="INVALID_FILE_TYPE",
            message=(
                "Unsupported file type. "
                f"Accepted formats: {', '.join(sorted(SUPPORTED_TYPES.keys()))}."
            ),
            status_code=415,
        )

    type_config = SUPPORTED_TYPES[type_key]

    # Check MIME type
    if content_type and content_type not in type_config["mime_types"]:
        # Allow application/octet-stream for binary types as browsers may send it
        if content_type != "application/octet-stream":
            raise AppError(
                code="INVALID_FILE_TYPE",
                message=(
                    f"File content type '{content_type}' does not match "
                    f"expected type for {type_config['display_name']}."
                ),
                status_code=415,
            )

    # Check magic bytes
    magic_check = type_config.get("magic_check")
    if magic_check is not None:
        if not magic_check(file_content):
            raise AppError(
                code="INVALID_FILE_TYPE",
                message="File content does not match its extension.",
                status_code=415,
            )

    # Check file size
    if file_size > MAX_FILE_SIZE:
        raise AppError(
            code="FILE_TOO_LARGE",
            status_code=413,
        )

    return type_key


# Backward compatibility — validate_pdf_upload is kept for existing code paths.
def validate_pdf_upload(
    *,
    filename: str,
    content_type: str,
    file_content: bytes,
    file_size: int,
) -> None:
    """Validate a PDF file upload (legacy, delegates to validate_file_upload)."""
    type_key = validate_file_upload(
        filename=filename,
        content_type=content_type,
        file_content=file_content,
        file_size=file_size,
    )
    if type_key != "pdf":
        raise AppError(code="INVALID_FILE_TYPE", status_code=415)


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------


def compute_sha256(file_bytes: bytes) -> str:
    """Compute SHA-256 hash of file bytes."""
    return hashlib.sha256(file_bytes).hexdigest()


def check_duplicate(conn, sha256_hash: str) -> dict | None:
    """Check if a document with the given SHA-256 hash already exists.

    Returns the existing document row as a dict, or None if no duplicate.
    """
    row = conn.execute(
        "SELECT id, filename, mime_type, size_bytes, sha256, status, chunk_count, "
        "is_scanned, error_message, created_at FROM documents WHERE sha256 = ?",
        (sha256_hash,),
    ).fetchone()

    if row is None:
        return None

    return dict(row)


# ---------------------------------------------------------------------------
# Filesystem
# ---------------------------------------------------------------------------


def validate_document_id(doc_id: str) -> uuid.UUID:
    """Validate that a string is a valid UUID and return the UUID object.

    Raises AppError(UUID_INVALID, 404) on failure.
    """
    try:
        return uuid.UUID(doc_id)
    except (ValueError, AttributeError):
        raise AppError(code="UUID_INVALID", status_code=404)


def get_document_upload_path(doc_id: str) -> Path:
    """Return the upload directory path for a document, with safety check.

    Always validates doc_id as UUID first and ensures the resolved path
    is within UPLOAD_BASE.
    """
    validated = validate_document_id(doc_id)
    upload_base = UPLOAD_BASE.resolve()

    target = (upload_base / str(validated)).resolve()

    if not str(target).startswith(str(upload_base)):
        raise AppError(
            code="UUID_INVALID",
            message="Path traversal detected.",
            status_code=400,
        )

    return target


def save_upload_file(doc_id: str, file_bytes: bytes, file_ext: str = ".pdf") -> Path:
    """Save uploaded file bytes to the document's upload directory.

    Creates data/uploads/{doc_id}/ and writes original{file_ext}.
    Returns the path to the saved file.
    """
    upload_dir = UPLOAD_BASE / doc_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / f"original{file_ext}"
    file_path.write_bytes(file_bytes)
    logger.info("Saved uploaded file: %s (%d bytes)", file_path, len(file_bytes))
    return file_path


def delete_document_files(doc_id: str) -> None:
    """Delete all filesystem resources for a document.

    Removes data/uploads/{doc_id}/ recursively.
    """
    import shutil

    upload_dir = UPLOAD_BASE / doc_id
    if upload_dir.exists():
        shutil.rmtree(upload_dir)
        logger.info("Deleted upload directory: %s", upload_dir)


def get_document_file_path(doc_id: str) -> Path | None:
    """Return the path to the stored file for a document.

    Scans the upload directory for any original.* file.
    Returns None if no file is found.
    """
    upload_dir = UPLOAD_BASE / doc_id
    if not upload_dir.exists():
        return None

    orig_files = list(upload_dir.glob("original.*"))
    return orig_files[0] if orig_files else None
