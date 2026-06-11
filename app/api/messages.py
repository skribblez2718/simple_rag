"""SSE streaming endpoint for chat messages.

POST /api/conversations/{id}/messages/stream

Emits SSE events in order:
    status(retrieving) -> tokens... -> sources -> status(done) -> [done]

Error scenario: error event with code and message.
Client disconnect: cancels the LangGraph run.
"""

# ruff: noqa: E501

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.core.errors import AppError
from app.db.schema import get_db_connection
from app.graph.state import RAGState

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["messages"])

MAX_CONCURRENT_SSE = 5
SSE_TIMEOUT = 300  # 5 minutes per connection

_concurrent_connections = 0


def _sse_event(event: str, data: dict | str) -> str:
    """Format a Server-Sent Event."""
    if isinstance(data, dict):
        data = json.dumps(data)
    return f"event: {event}\ndata: {data}\n\n"


async def _stream_chat(conv_id: str, user_message: str, request: Request) -> str:
    """Generator that yields SSE events for the chat pipeline.

    Uses the compiled LangGraph for state transitions (load, decide, retrieve,
    compose, persist, finalize).  Only ChatOllama streaming is handled outside
    the graph because LLM token streaming is inherently external.
    """
    global _concurrent_connections

    if _concurrent_connections >= MAX_CONCURRENT_SSE:
        yield _sse_event("error", {
            "code": "TOO_MANY_CONNECTIONS",
            "message": "Maximum concurrent SSE connections reached.",
        })
        return

    _concurrent_connections += 1

    try:
        # ------------------------------------------------------------------
        # 1. Build initial state
        # ------------------------------------------------------------------
        initial_state: RAGState = {
            "conversation_id": conv_id,
            "user_message": user_message,
            "messages": [],
            "selected_model": "",
            "system_prompt": "You are a helpful assistant.",
            "scoped_documents": [],
            "chunks": [],
            "citations": [],
            "retrieval_phase": "",
            "context_text": "",
            "assistant_content": "",
            "error_message": "",
            "message_id": "",
            "_llm_messages": [],
            "_auto_title": "",
        }

        # Emit status: loading
        yield _sse_event("status", {
            "phase": "loading",
            "message": "Loading conversation context...",
        })

        # ------------------------------------------------------------------
        # 2. Check Ollama reachability
        # ------------------------------------------------------------------
        from app.services.ollama_proxy import check_ollama_status

        if not check_ollama_status():
            yield _sse_event("error", {
                "code": "OLLAMA_UNREACHABLE",
                "message": (
                    "Ollama is not reachable. "
                    "Please ensure Ollama is running on localhost:11434."
                ),
            })
            return

        if await request.is_disconnected():
            return

        # ------------------------------------------------------------------
        # 3. Run LangGraph for full state transitions
        #    (load → decide → retrieve → compose → persist → finalize)
        #    The graph persists turn with empty assistant_content here;
        #    we update it after streaming below.
        # ------------------------------------------------------------------
        from app.graph.graph import graph

        try:
            # Run graph.invoke() — state flows through all six nodes.
            # compose_answer only prepares _llm_messages (no LLM call).
            # persist_turn inserts the turn with empty assistant_content.
            graph_state = graph.invoke(initial_state)
        except Exception as exc:
            logger.error("Graph invocation failed: %s", exc)

            # Fallback: use load + retrieve nodes for retrieval status
            from app.graph.nodes import load_conversation_context, retrieve_context
            load_state = load_conversation_context(initial_state)
            graph_state = retrieve_context(load_state)
            # compose_answer is skipped — we handle fallback below
            if "_llm_messages" not in graph_state:  # type: ignore[operator]
                graph_state["_llm_messages"] = [  # type: ignore[index]
                    {"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": user_message},
                ]

        # ------------------------------------------------------------------
        # 4. Emit status based on retrieval phase
        # ------------------------------------------------------------------
        retrieval_phase = graph_state.get("retrieval_phase", "")
        if retrieval_phase == "retrieving":
            yield _sse_event("status", {
                "phase": "retrieving",
                "message": "Searching documents...",
            })
        elif retrieval_phase == "no_sources":
            yield _sse_event("status", {
                "phase": "no_sources",
                "message": "No relevant information found in selected documents.",
            })

        # Emit sources if any
        citations = graph_state.get("citations", [])
        if citations:
            yield _sse_event("sources", {"citations": citations})

        # ------------------------------------------------------------------
        # 5. Stream ChatOllama tokens
        # ------------------------------------------------------------------
        llm_messages = graph_state.get("_llm_messages", [])

        yield _sse_event("status", {
            "phase": "drafting",
            "message": "Generating response...",
        })

        if await request.is_disconnected():
            return

        from langchain_ollama import ChatOllama

        model_name = graph_state.get("selected_model") or "llama3.1:8b"
        chat_model = ChatOllama(
            model=model_name,
            base_url="http://localhost:11434",
            keep_alive=1800,
            timeout=60,
        )

        assistant_content = ""

        # ------------------------------------------------------------------
        # Cold-load retry: Ollama may return done_reason=load with no tokens
        # when the model is not yet in memory. Retry once after warmup delay.
        # ------------------------------------------------------------------
        max_attempts = 2
        warmup_delay = 3.0  # seconds

        # Token buffer — filled by async stream iteration inside wait_for
        token_buffer: list[str] = []

        async def _collect_stream(attempt: int) -> bool:
            """Collect tokens from the ChatOllama stream.
            Returns True if any content was received, False on cold-load."""
            nonlocal assistant_content
            stream = chat_model.astream(llm_messages)
            async for chunk in stream:
                content = ""
                if hasattr(chunk, "content"):
                    content = chunk.content
                elif isinstance(chunk, dict):
                    content = chunk.get("content", "")

                # Detect cold-load: response_metadata is a dict in
                # langchain-ollama; getattr on a dict always returns the
                # default. So we must use the dict.get() branch, not the
                # getattr branch.
                done_reason = ""
                if isinstance(chunk, dict):
                    meta = chunk.get("response_metadata", {})
                    done_reason = meta.get("done_reason", "") if isinstance(meta, dict) else ""
                # (For an object-style chunk we keep the getattr fallback,
                # though langchain-ollama doesn't use that path.)

                if content:
                    assistant_content += content
                    token_buffer.append(content)

                if done_reason == "load" and not token_buffer:
                    # Model is cold-loading — return False to trigger retry
                    return False

            return len(token_buffer) > 0

        for attempt in range(1, max_attempts + 1):
            token_buffer.clear()

            try:
                had_content = await asyncio.wait_for(
                    _collect_stream(attempt),
                    timeout=SSE_TIMEOUT,
                )

                if await request.is_disconnected():
                    return

                # Yield buffered tokens
                for token in token_buffer:
                    yield _sse_event("token", {"content": token})

                if had_content or attempt >= max_attempts:
                    break

                # Warmup retry
                logger.info(
                    "Model %s cold-load detected — retrying in %ss (attempt %d/%d)",
                    model_name,
                    warmup_delay,
                    attempt,
                    max_attempts,
                )
                yield _sse_event("status", {
                    "phase": "warmup",
                    "message": f"Model is warming up (attempt {attempt}/{max_attempts})...",
                })
                await asyncio.sleep(warmup_delay)

                if await request.is_disconnected():
                    return

            except TimeoutError:
                logger.warning(
                    "SSE stream timed out after %ss for conversation %s",
                    SSE_TIMEOUT,
                    conv_id,
                )
                yield _sse_event("error", {
                    "code": "STREAM_TIMEOUT",
                    "message": "Response took too long. Please try again.",
                })
                return
            except Exception as exc:
                logger.error("Ollama streaming failed (attempt %d): %s", attempt, exc)
                if attempt >= max_attempts:
                    yield _sse_event("error", {
                        "code": "STREAM_ERROR",
                        "message": "Failed to generate response.",
                    })
                    return
                await asyncio.sleep(warmup_delay)

        if not assistant_content and not await request.is_disconnected():
            yield _sse_event("error", {
                "code": "STREAM_ERROR",
                "message": "Model failed to warm up. Please try again.",
            })
            return

        # ------------------------------------------------------------------
        # 6. Update the persisted assistant message with actual content
        # ------------------------------------------------------------------
        message_id = graph_state.get("message_id", "")
        if not await request.is_disconnected():
            if message_id and assistant_content:
                conn = get_db_connection()
                try:
                    conn.execute(
                        "UPDATE messages SET content = ? WHERE id = ?",
                        (assistant_content, int(message_id)),
                    )
                    conn.commit()
                finally:
                    conn.close()

            # Emit done event
            yield _sse_event("status", {"phase": "done", "message": "Response complete."})
            yield _sse_event("done", {
                "message_id": message_id,
                "citations": citations,
            })

    except asyncio.CancelledError:
        logger.info("SSE connection cancelled for conversation %s", conv_id)
    except Exception as exc:
        logger.error("SSE stream error: %s", exc, exc_info=True)
        yield _sse_event("error", {
            "code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred.",
        })
    finally:
        _concurrent_connections -= 1


@router.post("/{conversation_id}/messages/stream")
async def stream_message(conversation_id: str, body: dict, request: Request):
    """SSE streaming endpoint for chat messages.

    Request body: {"content": "user message text"}

    Returns: text/event-stream with status, token, sources, done, error events.
    """
    user_message = body.get("content", "")
    if not user_message.strip():
        raise AppError(
            code="INTERNAL_ERROR",
            message="Message content is required.",
            status_code=400,
        )

    # Verify conversation exists
    conn = get_db_connection()
    try:
        conv = conn.execute(
            "SELECT id, selected_model FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone()
        if conv is None:
            raise AppError(code="CONVERSATION_NOT_FOUND", status_code=404)

        # Validate that a model is selected
        selected_model = conv["selected_model"]
        if not selected_model or not selected_model.strip():
            raise AppError(
                code="MODEL_NOT_SELECTED",
                message="No chat model selected for this conversation. Please select a model before sending a message.",
                status_code=400,
            )
    finally:
        conn.close()

    return StreamingResponse(
        _stream_chat(conversation_id, user_message, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
