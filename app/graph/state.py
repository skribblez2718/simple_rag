"""LangGraph state definition for the RAG conversation workflow.

State carries messages, document scoping, retrieval results, and citations
through the 6-node pipeline.
"""

from __future__ import annotations

from typing import Any, TypedDict


class RAGState(TypedDict):
    """Shared state flowing through the LangGraph workflow.

    Nodes may read/write any field.  The ``messages`` list uses a custom
    reducer (add_messages) so that each node appends rather than replaces.
    """

    # --- Input ---
    conversation_id: str
    user_message: str  # raw text from the user

    # --- Conversation context ---
    messages: list[dict[str, Any]]  # chat history (last 20 turns)
    selected_model: str
    system_prompt: str
    scoped_documents: list[str]  # list of document_ids

    # --- Retrieval ---
    chunks: list[dict[str, Any]]  # raw Chroma results
    citations: list[dict[str, Any]]  # normalized citation dicts
    retrieval_phase: str  # "retrieving" | "no_sources" | "done"

    # --- Generation ---
    context_text: str  # formatted context for the LLM
    assistant_content: str  # accumulated assistant tokens
    error_message: str  # set on failure

    # --- Persistence ---
    message_id: str  # the created message row id after persist_turn

    # --- SSE pass-through ---
    # Internal-use fields that nodes write and the SSE handler reads back
    # from graph.invoke()'s return value. Declared here so LangGraph
    # preserves them through state transitions; unknown keys get dropped
    # by the StateGraph reducer on invoke().
    _llm_messages: list[dict[str, Any]]  # prepared chat-model messages
    _auto_title: str  # set by persist_turn if title was auto-generated
