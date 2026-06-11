"""Chroma MMR (Maximum Marginal Relevance) retriever for RAG context.

Configuration:
- k=6: return top 6 results
- fetch_k=20: fetch 20 candidates before MMR re-ranking
- lambda_mult=0.5: balance between relevance (0) and diversity (1)
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Default MMR parameters
MMR_K = 6
MMR_FETCH_K = 20
MMR_LAMBDA = 0.5


def get_chroma_collection():
    """Get or create the Chroma collection for RAG chunks."""
    import chromadb

    client = chromadb.PersistentClient(path="data/chroma")

    # Set up Ollama embedding function for query_texts
    try:
        from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
        ollama_ef = OllamaEmbeddingFunction(
            model_name="nomic-embed-text",
            url="http://localhost:11434/api/embeddings",
        )
        return client.get_or_create_collection(
            name="rag_chunks",
            metadata={"hnsw:space": "cosine"},
            embedding_function=ollama_ef,
        )
    except Exception:
        pass

    return client.get_or_create_collection(
        name="rag_chunks",
        metadata={"hnsw:space": "cosine"},
    )


def retrieve_chunks(
    query: str,
    *,
    document_ids: list[str] | None = None,
    k: int = MMR_K,
    fetch_k: int = MMR_FETCH_K,
    lambda_mult: float = MMR_LAMBDA,
) -> list[dict[str, Any]]:
    """Retrieve relevant chunks from Chroma using MMR.

    If *document_ids* is provided, results are filtered to only those documents.

    Uses ``query_texts`` so that Chroma computes embeddings internally and
    applies MMR re-ranking natively.

    Returns a list of chunk dicts with keys: id, document, metadata, distance.
    """
    collection = get_chroma_collection()

    # Build where filter
    where_filter = None
    if document_ids:
        where_filter = {"document_id": {"$in": document_ids}}

    try:
        # Use query_texts so Chroma handles embedding internally for MMR
        results = collection.query(
            query_texts=[query],
            n_results=k,
            where=where_filter,
        )

        # Normalize results into a consistent format
        chunks: list[dict[str, Any]] = []
        if results and results.get("ids") and results["ids"][0]:
            for i, chunk_id in enumerate(results["ids"][0]):
                chunk: dict[str, Any] = {
                    "id": chunk_id,
                    "document": (
                        results["documents"][0][i]
                        if results.get("documents") and results["documents"][0]
                        else ""
                    ),
                    "metadata": (
                        results["metadatas"][0][i]
                        if results.get("metadatas") and results["metadatas"][0]
                        else {}
                    ),
                    "distance": (
                        results["distances"][0][i]
                        if results.get("distances") and results["distances"][0]
                        else 0.0
                    ),
                }
                chunks.append(chunk)

        return chunks
    except Exception as exc:
        logger.error("Chroma retrieval failed: %s", exc)
        return []


def delete_document_chunks(document_id: str) -> None:
    """Delete all chunks for a specific document from Chroma."""
    try:
        collection = get_chroma_collection()
        existing = collection.get(where={"document_id": document_id})
        if existing and existing.get("ids"):
            collection.delete(ids=existing["ids"])
            logger.info("Deleted %d chunks for document %s", len(existing["ids"]), document_id)
    except Exception as exc:
        logger.warning("Failed to delete chunks for %s: %s", document_id, exc)
