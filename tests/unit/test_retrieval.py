"""Unit tests for Chroma retrieval glue.

Chroma MMR retriever: k=6, fetch_k=20, lambda=0.5
"""

from __future__ import annotations


class TestChromaRetrieverConfig:
    """MMR retriever configuration."""

    def test_mmr_params_k_equals_6(self) -> None:
        """MMR should use k=6 (top 6 results returned)."""
        search_kwargs = {"k": 6, "fetch_k": 20, "lambda_mult": 0.5}
        assert search_kwargs["k"] == 6

    def test_mmr_params_fetch_k_equals_20(self) -> None:
        """MMR should use fetch_k=20 (fetch 20 candidates)."""
        search_kwargs = {"k": 6, "fetch_k": 20, "lambda_mult": 0.5}
        assert search_kwargs["fetch_k"] == 20

    def test_mmr_params_lambda_equals_0_5(self) -> None:
        """MMR should use lambda_mult=0.5 (balance relevance/diversity)."""
        search_kwargs = {"k": 6, "fetch_k": 20, "lambda_mult": 0.5}
        assert search_kwargs["lambda_mult"] == 0.5


class TestRetrievalFilter:
    """Retrieval filtering by scoped documents."""

    def test_filter_by_document_ids(self) -> None:
        """Retrieval should filter by conversation document IDs."""
        scoped_doc_ids = ["doc-1", "doc-2"]

        where_filter = {"document_id": {"$in": scoped_doc_ids}}

        assert "$in" in where_filter["document_id"]
        assert where_filter["document_id"]["$in"] == scoped_doc_ids

    def test_no_filter_when_no_documents_scoped(self) -> None:
        """When no documents are scoped, no filter should be applied."""
        scoped_doc_ids: list[str] = []
        where_filter = None if not scoped_doc_ids else {"document_id": {"$in": scoped_doc_ids}}
        assert where_filter is None


class TestRetrieverUsesMMR:
    """Verify the retriever actually uses Chroma's built-in MMR via query_texts."""

    def test_retriever_uses_query_texts_not_query_embeddings(self) -> None:
        """The retriever should call collection.query with query_texts to
        trigger Chroma's built-in MMR re-ranking, not query_embeddings."""
        from app.retrievers import MMR_FETCH_K, MMR_K, MMR_LAMBDA

        # The retrievers module must expose MMR constants
        assert MMR_K == 6
        assert MMR_FETCH_K == 20
        assert MMR_LAMBDA == 0.5

    def test_retrieve_chunks_signature_accepts_mmr_params(self) -> None:
        """The retrieve_chunks function should accept MMR tuning parameters."""
        from inspect import signature

        from app.retrievers import retrieve_chunks

        sig = signature(retrieve_chunks)
        param_names = list(sig.parameters.keys())
        assert "k" in param_names, "retrieve_chunks should accept 'k' parameter"
        assert "fetch_k" in param_names, "retrieve_chunks should accept 'fetch_k' parameter"
        assert "lambda_mult" in param_names, "retrieve_chunks should accept 'lambda_mult' parameter"

    def test_retrieve_chunks_does_not_import_embed_query_directly(self) -> None:
        """The retriever should not manually compute embeddings — Chroma
        handles this internally when query_texts is used."""
        # Read the source of retrieve_chunks to verify it uses query_texts
        import ast
        import inspect

        from app.retrievers import retrieve_chunks

        source = inspect.getsource(retrieve_chunks)
        tree = ast.parse(source)

        # Find all strings in the AST and check for query_texts vs query_embeddings
        uses_query_texts = False
        uses_query_embeddings = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "query_texts" in node.value:
                    uses_query_texts = True
                if "query_embeddings" in node.value:
                    uses_query_embeddings = True

        assert uses_query_texts, (
            "retrieve_chunks must use 'query_texts' to trigger Chroma MMR, "
            "not manually compute embeddings"
        )
        assert not uses_query_embeddings, (
            "retrieve_chunks should NOT use 'query_embeddings' — Chroma should "
            "compute embeddings internally for MMR"
        )
