"""LangGraph nodes for the RAG conversation workflow.

Pipeline:
1. load_conversation_context — load messages, system prompt, documents from DB
2. decide_mode — route to RAG or chat-only path
3. retrieve_context — Chroma MMR retrieval
4. compose_answer — ChatOllama generation
5. persist_turn — save to SQLite
6. finalize_response — emit final state
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.db.schema import get_db_connection
from app.graph.state import RAGState

logger = logging.getLogger(__name__)

MAX_HISTORY_TURNS = 20  # cap messages carried in LangGraph state
MAX_CONTEXT_TOKENS = 4000  # rough token budget for context


# ---------------------------------------------------------------------------
# Node 1: load_conversation_context
# ---------------------------------------------------------------------------


def load_conversation_context(state: RAGState) -> RAGState:
    """Load conversation history, system prompt, and scoped documents from DB."""
    conn = get_db_connection()
    try:
        conv_id = state["conversation_id"]

        # Load conversation metadata
        conv = conn.execute(
            "SELECT title, selected_model FROM conversations WHERE id = ?",
            (conv_id,),
        ).fetchone()
        if conv:
            state["selected_model"] = conv["selected_model"] or ""

        # If the conversation has no model set yet, fall back to
        # last_used_model from app_settings so the first chat works
        # without forcing the user to manually pick a model first.
        # This is the most common first-action on a brand-new
        # conversation; we silently upgrade rather than 400.
        if not state["selected_model"]:
            setting_row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'last_used_model'"
            ).fetchone()
            if setting_row and setting_row["value"]:
                state["selected_model"] = setting_row["value"]
                # Persist this onto the conversation so future messages
                # use the same model without re-reading the setting.
                conn.execute(
                    "UPDATE conversations SET selected_model = ? WHERE id = ?",
                    (setting_row["value"], conv_id),
                )

        # If still no model, that's a configuration error — the SSE
        # handler will return a 400 with a clear message. We don't
        # raise here because the graph should be resilient.

        # Load system prompt
        prompt_row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'system_prompt'"
        ).fetchone()
        if prompt_row and prompt_row["value"]:
            state["system_prompt"] = prompt_row["value"]

        # Load messages (last N turns = 2*N messages)
        msg_rows = conn.execute(
            "SELECT role, content, citations_json FROM messages "
            "WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?",
            (conv_id, MAX_HISTORY_TURNS * 2),
        ).fetchall()

        # Reverse to chronological order
        state["messages"] = [
            {"role": r["role"], "content": r["content"]}
            for r in reversed(msg_rows)
        ]

        # Load scoped documents (explicitly linked to this conversation).
        doc_rows = conn.execute(
            "SELECT document_id FROM conversation_documents WHERE conversation_id = ?",
            (conv_id,),
        ).fetchall()
        scoped = [r["document_id"] for r in doc_rows]

        # If no explicit scoping, fall back to ALL ready documents.
        # This is the designed behavior: documents are globally
        # available to every conversation by default, matching the
        # user's mental model of "I uploaded a doc, now I can ask
        # questions about it." The conversation_documents join table
        # is opt-IN for per-conversation scoping.
        if not scoped:
            ready_rows = conn.execute(
                "SELECT id FROM documents WHERE status = 'ready'"
            ).fetchall()
            scoped = [r["id"] for r in ready_rows]

        state["scoped_documents"] = scoped

        logger.info(
            "Loaded context: %d messages, %d documents, model=%s",
            len(state["messages"]),
            len(state["scoped_documents"]),
            state["selected_model"],
        )
    finally:
        conn.close()

    return state


# ---------------------------------------------------------------------------
# Node 2: decide_mode
# ---------------------------------------------------------------------------


def decide_mode(state: RAGState) -> str:
    """Decide whether to use RAG or chat-only mode.

    RAG: when documents are scoped AND we can retrieve chunks.
    Chat-only: when no documents are scoped.
    """
    has_docs = len(state.get("scoped_documents", [])) > 0

    if has_docs:
        return "retrieve_context"
    return "compose_answer"


# ---------------------------------------------------------------------------
# Node 3: retrieve_context
# ---------------------------------------------------------------------------


def retrieve_context(state: RAGState) -> RAGState:
    """Retrieve relevant chunks from Chroma using MMR.

    Filters by scoped documents if any.
    """
    state["retrieval_phase"] = "retrieving"

    try:
        from app.retrievers import retrieve_chunks
        from app.services.citation import normalize_citations

        chunks = retrieve_chunks(
            state["user_message"],
            document_ids=state.get("scoped_documents") if state.get("scoped_documents") else None,
        )

        state["chunks"] = chunks
        state["citations"] = normalize_citations(chunks)

        if not chunks:
            state["retrieval_phase"] = "no_sources"
            logger.info("No chunks retrieved — grounded fallback")
        else:
            state["retrieval_phase"] = "done"
            logger.info("Retrieved %d chunks", len(chunks))

            # Build context text from chunks
            context_parts = []
            for chunk in chunks:
                meta = chunk.get("metadata", {})
                doc_content = chunk.get("document", "")
                src = f"[{meta.get('filename', '?')}, p.{meta.get('page', '?')}]"
                context_parts.append(f"{src}\n{doc_content}")
            state["context_text"] = "\n\n---\n\n".join(context_parts)

    except Exception as exc:
        logger.error("Retrieval failed: %s", exc)
        state["retrieval_phase"] = "no_sources"
        state["chunks"] = []
        state["citations"] = []

    return state


# ---------------------------------------------------------------------------
# Node 4: compose_answer
# ---------------------------------------------------------------------------


def compose_answer(state: RAGState) -> RAGState:
    """Compose the assistant answer using ChatOllama.

    For RAG mode: system prompt + context + history + user message.
    For chat-only: system prompt + history + user message.

    The actual streaming happens in the SSE handler; this node prepares
    the prompt and sets up for streaming.
    """
    messages_for_llm: list[dict[str, str]] = []

    # System prompt
    sys_prompt = state.get("system_prompt", "You are a helpful assistant.")

    # Add RAG context if available
    if state.get("context_text") and state.get("retrieval_phase") == "done":
        sys_prompt += (
            "\n\nHere are relevant document excerpts to help answer the question. "
            "Always cite your sources using the [filename, page] notation:\n\n"
            + state["context_text"]
        )
    elif state.get("retrieval_phase") == "no_sources" and state.get("scoped_documents"):
        sys_prompt += (
            "\n\nNo relevant information was found in the selected documents. "
            "Please let the user know that their question could not be answered "
            "from the available documents."
        )

    messages_for_llm.append({"role": "system", "content": sys_prompt})

    # Add conversation history (last 20 turns already loaded)
    for msg in state.get("messages", []):
        messages_for_llm.append({"role": msg["role"], "content": msg["content"]})

    # Add current user message
    messages_for_llm.append({"role": "user", "content": state["user_message"]})

    # Store prepared messages on state for the SSE handler. _llm_messages
    # is declared on RAGState so LangGraph preserves it through invoke().
    state["_llm_messages"] = messages_for_llm  # type: ignore[typeddict-unknown-key]

    return state


# ---------------------------------------------------------------------------
# Node 5: persist_turn
# ---------------------------------------------------------------------------


def persist_turn(state: RAGState) -> RAGState:
    """Persist the user message and assistant response to SQLite.

    Also updates the conversation updated_at timestamp.
    """
    conn = get_db_connection()
    try:
        import json

        conv_id = state["conversation_id"]
        now = datetime.now(UTC).isoformat()

        citations_json = json.dumps(state.get("citations", []))

        # Insert user message
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) "
            "VALUES (?, 'user', ?, ?)",
            (conv_id, state["user_message"], now),
        )

        # Insert assistant message
        cursor = conn.execute(
            "INSERT INTO messages (conversation_id, role, content, citations_json, created_at) "
            "VALUES (?, 'assistant', ?, ?, ?)",
            (conv_id, state.get("assistant_content", ""), citations_json, now),
        )
        state["message_id"] = str(cursor.lastrowid)

        # Update conversation timestamp
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conv_id),
        )

        # Auto-title: if title is still default, use first user message
        conv = conn.execute(
            "SELECT title FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        if conv and conv["title"] == "New Conversation":
            first_content = state["user_message"].strip()
            if first_content:
                title = first_content[:80]
                conn.execute(
                    "UPDATE conversations SET title = ? WHERE id = ?",
                    (title, conv_id),
                )
                state["_auto_title"] = title  # type: ignore[typeddict-unknown-key]

        conn.commit()
    finally:
        conn.close()

    return state


# ---------------------------------------------------------------------------
# Node 6: finalize_response
# ---------------------------------------------------------------------------


def finalize_response(state: RAGState) -> RAGState:
    """Finalize the response — marker node.

    The SSE handler reads this state after graph execution and emits the
    final 'done' event with message_id and citations.
    """
    state["retrieval_phase"] = "done"
    return state


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _estimate_tokens(messages: list[dict[str, str]]) -> int:
    """Naive token estimate: ~4 chars per token."""
    total = 0
    for m in messages:
        total += len(m.get("content", "")) // 4
    return total
