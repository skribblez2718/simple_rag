"""Structured error handling for the Simple RAG API.

All API error responses follow::

    { "error": { "code": "DISTINCT_CODE", "message": "Human-readable" } }

Stack traces and internal details are never exposed to clients.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Error codes — kept as a dict for easy lookup; values are default messages.
# ---------------------------------------------------------------------------

ERROR_CODES: dict[str, str] = {
    "EMBEDDING_NOT_READY": (
        "Embedding model is not installed. Upload is blocked until an embedding model is available."
    ),
    "DOCUMENT_DUPLICATE": "This file has already been uploaded.",
    "FILE_TOO_LARGE": "File exceeds the maximum size of 100 MB.",
    "INVALID_FILE_TYPE": "Only PDF files are accepted.",
    "MODEL_NOT_SELECTED": (
        "No chat model selected for this conversation. "
        "Please select a model before sending a message."
    ),
    "MODEL_NOT_FOUND": "The requested model was not found.",
    "OLLAMA_UNREACHABLE": (
        "Ollama is not reachable. Please ensure Ollama is running on localhost:11434."
    ),
    "DOCUMENT_NOT_FOUND": "The requested document was not found.",
    "CONVERSATION_NOT_FOUND": "The requested conversation was not found.",
    "JOB_NOT_FOUND": "The requested ingestion job was not found.",
    "INVALID_PAGE_SIZE": "Page size must be between 1 and 100.",
    "INTERNAL_ERROR": "An unexpected error occurred.",
    "DOCUMENT_SCANNED": "This PDF appears to be scanned and contains no extractable text.",
    "UUID_INVALID": "The provided document ID is not a valid UUID.",
}


class AppError(Exception):
    """Application-level error with a distinct code and HTTP status."""

    def __init__(self, code: str, message: str | None = None, status_code: int = 400) -> None:
        super().__init__(message or ERROR_CODES.get(code, "Unknown error"))
        self.code = code
        self.status_code = status_code
        self._message = message or ERROR_CODES.get(code, "Unknown error")

    @property
    def message(self) -> str:
        return self._message


def error_response(err: AppError) -> dict[str, Any]:
    """Build a sanitized error response dict (no stack traces)."""
    return {
        "error": {
            "code": err.code,
            "message": err.message,
        }
    }


def internal_error(exc: Exception) -> AppError:
    """Wrap an unexpected exception into a sanitized internal error.

    The original exception message is NOT included — clients only see a
    generic message.
    """
    return AppError(
        code="INTERNAL_ERROR",
        message=ERROR_CODES["INTERNAL_ERROR"],
        status_code=500,
    )
