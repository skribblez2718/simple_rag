"""Citation normalization service.

Normalizes Chroma retrieval results into consistent citation dicts with
fields: document_id, filename, page, chunk_index, excerpt.
"""

from __future__ import annotations

from typing import Any


def normalize_citation(chunk_metadata: dict[str, Any], page_content: str) -> dict[str, Any]:
    """Normalize a single Chroma chunk into a citation dict.

    Excerpt is truncated to 200 characters.
    """
    return {
        "document_id": chunk_metadata.get("document_id", ""),
        "filename": chunk_metadata.get("filename", "unknown"),
        "page": chunk_metadata.get("page", 0),
        "chunk_index": chunk_metadata.get("chunk_index", 0),
        "excerpt": page_content[:200],
    }


def normalize_citations(
    chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Normalize a list of Chroma retrieval results into citation dicts."""
    citations = []
    for chunk in chunks:
        meta = chunk.get("metadata", {})
        content = chunk.get("page_content", chunk.get("document", ""))
        citations.append(normalize_citation(meta, content))
    return citations


def citations_to_json(citation_dicts: list[dict[str, Any]]) -> str:
    """Serialize citations to a JSON string for storage."""
    import json

    return json.dumps(citation_dicts, ensure_ascii=False)
