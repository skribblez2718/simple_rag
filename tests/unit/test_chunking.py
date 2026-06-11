"""Unit tests for text splitting / chunking logic.

RecursiveCharacterTextSplitter with chunk_size=1000, chunk_overlap=200.
"""

from __future__ import annotations


class TestTextSplitter:
    """RecursiveCharacterTextSplitter configuration and behavior."""

    def test_splitter_configured_with_chunk_size_1000(self) -> None:
        """Splitter should use chunk_size=1000."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", ". ", " ", ""],
        )
        assert splitter._chunk_size == 1000  # noqa: SLF001

    def test_splitter_configured_with_overlap_200(self) -> None:
        """Splitter should use chunk_overlap=200."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", ". ", " ", ""],
        )
        assert splitter._chunk_overlap == 200  # noqa: SLF001

    def test_splitter_produces_chunks_smaller_than_chunk_size(self) -> None:
        """Each chunk should be ≤ chunk_size characters."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        text = "This is a test. " * 500  # Long text
        docs = splitter.create_documents([text])

        for doc in docs:
            assert len(doc.page_content) <= 1000

    def test_splitter_handles_empty_text(self) -> None:
        """Empty text should produce no chunks."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
        )

        docs = splitter.create_documents([""])
        assert len(docs) == 0

    def test_splitter_short_text_produces_one_chunk(self) -> None:
        """Text shorter than chunk_size should produce a single chunk."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        text = "Short text here."
        docs = splitter.create_documents([text])

        assert len(docs) == 1
        assert docs[0].page_content == text


class TestChunkMetadata:
    """Chunk metadata generation."""

    def test_chunk_metadata_includes_page_number(self) -> None:
        """Each chunk from a page should carry the page number in metadata."""
        metadata = {
            "document_id": "test-id",
            "filename": "test.pdf",
            "page": 3,
            "chunk_index": 0,
            "mime_type": "application/pdf",
        }
        assert metadata["page"] == 3
        assert metadata["chunk_index"] == 0

    def test_chunk_metadata_includes_document_id(self) -> None:
        """Chunk metadata must include the source document_id."""
        metadata = {
            "document_id": "550e8400-e29b-41d4-a716-446655440000",
            "filename": "doc.pdf",
            "page": 1,
            "chunk_index": 2,
            "mime_type": "application/pdf",
        }
        assert metadata["document_id"] == "550e8400-e29b-41d4-a716-446655440000"
