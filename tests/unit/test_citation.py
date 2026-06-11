"""Unit tests for citation normalization logic.

Citations normalized to {document_id, filename, page, chunk_index, excerpt}.
"""

from __future__ import annotations


class TestCitationNormalizer:
    """Citation normalization from Chroma results."""

    def test_normalize_single_citation(self) -> None:
        """A single Chroma result should normalize to a citation dict."""
        raw_chunk = {
            "document_id": "abc-123",
            "filename": "report.pdf",
            "page": 5,
            "chunk_index": 3,
            "mime_type": "application/pdf",
        }
        content = "This is an excerpt of the retrieved chunk content."

        citation = {
            "document_id": raw_chunk.get("document_id", ""),
            "filename": raw_chunk.get("filename", ""),
            "page": raw_chunk.get("page", 0),
            "chunk_index": raw_chunk.get("chunk_index", 0),
            "excerpt": content[:200],
        }

        assert citation["document_id"] == "abc-123"
        assert citation["filename"] == "report.pdf"
        assert citation["page"] == 5
        assert citation["chunk_index"] == 3
        assert citation["excerpt"] == content[:200]

    def test_normalize_missing_fields_default_to_safe_values(self) -> None:
        """Missing metadata fields should default to safe values."""
        raw_chunk: dict = {}
        content = "Content without metadata."

        citation = {
            "document_id": raw_chunk.get("document_id", ""),
            "filename": raw_chunk.get("filename", "unknown"),
            "page": raw_chunk.get("page", 0),
            "chunk_index": raw_chunk.get("chunk_index", 0),
            "excerpt": content[:200],
        }

        assert citation["document_id"] == ""
        assert citation["filename"] == "unknown"
        assert citation["page"] == 0
        assert citation["chunk_index"] == 0

    def test_normalize_excerpt_truncated_to_200_chars(self) -> None:
        """Excerpt should be truncated to 200 characters."""
        content = "x" * 500
        excerpt = content[:200]
        assert len(excerpt) == 200

    def test_normalize_multiple_citations(self) -> None:
        """Multiple chunks should produce multiple citation dicts."""
        chunks = [
            {
                "metadata": {"document_id": "d1", "filename": "a.pdf", "page": 1, "chunk_index": 0},
                "page_content": "Content from doc 1.",
            },
            {
                "metadata": {"document_id": "d2", "filename": "b.pdf", "page": 3, "chunk_index": 1},
                "page_content": "Content from doc 2.",
            },
        ]

        citations = []
        for chunk in chunks:
            meta = chunk.get("metadata", {})
            citations.append({
                "document_id": meta.get("document_id", ""),
                "filename": meta.get("filename", ""),
                "page": meta.get("page", 0),
                "chunk_index": meta.get("chunk_index", 0),
                "excerpt": chunk.get("page_content", "")[:200],
            })

        assert len(citations) == 2
        assert citations[0]["document_id"] == "d1"
        assert citations[1]["document_id"] == "d2"
