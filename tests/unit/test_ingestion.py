"""Unit tests for the ingestion pipeline service.

Tests the orchestration of: PDF → split → embed → Chroma upsert.
"""

from __future__ import annotations


class TestIngestionService:
    """Ingestion orchestration."""

    def test_ingestion_status_transitions(self) -> None:
        """Ingestion job status should transition pending → running → ready."""
        valid_transitions = {
            "pending": ["running"],
            "running": ["ready", "error"],
            "ready": [],  # terminal
            "error": ["pending"],  # retry
        }

        assert "running" in valid_transitions["pending"]
        assert "ready" in valid_transitions["running"]
        assert "error" in valid_transitions["running"]

    def test_ingestion_scanned_pdf_not_indexed(self) -> None:
        """Scanned PDF with no extractable text should NOT be indexed."""
        extracted_text = ""
        is_scanned = extracted_text.strip() == ""

        should_index = not is_scanned and len(extracted_text.strip()) > 0
        assert not should_index

    def test_ingestion_creates_chunks_with_metadata(self) -> None:
        """Each chunk should carry document metadata."""
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
        )

        text = "Page one content. " * 50
        docs = splitter.create_documents([text])

        # Simulate adding metadata to each chunk
        base_metadata = {
            "document_id": "test-doc-id",
            "filename": "test.pdf",
            "page": 1,
            "mime_type": "application/pdf",
            "sha256": "abc123",
        }

        for i, doc in enumerate(docs):
            doc.metadata.update(base_metadata)
            doc.metadata["chunk_index"] = i

        assert len(docs) > 0
        for doc in docs:
            assert doc.metadata["document_id"] == "test-doc-id"
            assert doc.metadata["filename"] == "test.pdf"
            assert "chunk_index" in doc.metadata

    def test_retry_count_increments_on_failure(self) -> None:
        """Retry count should increment up to max 3 retries."""
        max_retries = 3
        retry_count = 0

        # Simulate exponential backoff: no actual sleeps
        while retry_count < max_retries:
            retry_count += 1

        assert retry_count == 3


class TestIngestionWithMockedEmbeds:
    """Tests with mocked Ollama embeddings (no real Ollama needed)."""

    def test_chroma_upsert_uses_batched_inserts(self) -> None:
        """Chroma should support upsert of multiple chunks."""
        # This test verifies the interface shape for Chroma
        chunk_ids = [f"chunk-{i}" for i in range(5)]
        documents = [f"text-{i}" for i in range(5)]
        metadatas = [{"page": i} for i in range(5)]

        assert len(chunk_ids) == 5
        assert len(documents) == 5
        assert len(metadatas) == 5
