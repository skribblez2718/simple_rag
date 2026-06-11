"""Document Pydantic schemas for request/response validation."""

from __future__ import annotations

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    """Public document representation returned by the API."""

    id: str
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    status: str
    chunk_count: int
    is_scanned: bool
    error_message: str | None = None
    created_at: str


class DocumentListResponse(BaseModel):
    """Paginated document list response."""

    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int


class DocumentPreviewResponse(BaseModel):
    """Text preview response — first 10,000 chars."""

    document_id: str
    filename: str
    text: str
    is_scanned: bool
    text_length: int


class ReindexResponse(BaseModel):
    """Response for reindex trigger."""

    job_id: str
    document_id: str
    status: str


class ErrorResponse(BaseModel):
    """Standard error response envelope."""

    error: dict[str, str]
