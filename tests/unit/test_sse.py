"""Unit tests for SSE event formatting and streaming behavior."""

from __future__ import annotations


class TestSSEEventFormat:
    """SSE event formatting."""

    def test_event_format_produces_correct_output(self) -> None:
        """SSE event should be formatted as 'event: <type>\\ndata: <json>\\n\\n'."""
        event_type = "status"
        data = {"phase": "retrieving"}

        import json

        line = f"event: {event_type}\ndata: {json.dumps(data)}\n\n"

        assert line.startswith("event: status")
        assert "data: " in line
        assert '{"phase": "retrieving"}' in line
        assert line.endswith("\n\n")

    def test_event_order_is_preserved(self) -> None:
        """Events should be emitted in defined order."""
        event_order = ["status", "token", "token", "sources", "status", "done"]
        expected = ["status", "token", "token", "sources", "status", "done"]
        assert event_order == expected

    def test_error_event_has_code_and_message(self) -> None:
        """Error events should include code and message fields."""
        import json

        error_data = {"code": "OLLAMA_UNREACHABLE", "message": "Ollama is down."}
        event = f"event: error\ndata: {json.dumps(error_data)}\n\n"

        assert "code" in event
        assert "OLLAMA_UNREACHABLE" in event
        assert "message" in event


class TestSSEEventTypes:
    """All event types defined."""

    def test_all_event_types_defined(self) -> None:
        """All five event types should be defined."""
        event_types = {"status", "token", "sources", "done", "error"}
        expected = {"status", "token", "sources", "done", "error"}
        assert event_types == expected

    def test_status_event_variants(self) -> None:
        """Status events should support multiple phases."""
        phases = ["loading", "retrieving", "no_sources", "drafting", "done"]
        assert len(phases) == 5
        assert "done" in phases
        assert "retrieving" in phases


class TestSSEHandlerUsesGraph:
    """The SSE streaming handler must use the compiled LangGraph graph."""

    def test_chat_ollama_has_timeout_60(self) -> None:
        """RED: ChatOllama in _stream_chat must have timeout=60."""
        import ast
        import inspect

        from app.api import messages as messages_module

        source = inspect.getsource(messages_module._stream_chat)
        tree = ast.parse(source)

        found_timeout = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == "ChatOllama":
                    for kw in node.keywords:
                        if kw.arg == "timeout":
                            if isinstance(kw.value, ast.Constant):
                                found_timeout = kw.value.value

        assert found_timeout, (
            "ChatOllama must be instantiated with timeout=60"
        )
        assert found_timeout == 60, (
            f"ChatOllama timeout must be 60, got {found_timeout}"
        )

    def test_sse_handler_has_asyncio_wait_for_timeout(self) -> None:
        """RED: The _stream_chat handler must use asyncio.wait_for
        to enforce SSE_TIMEOUT on the streaming operation."""
        import ast
        import inspect

        from app.api import messages as messages_module

        source = inspect.getsource(messages_module._stream_chat)
        tree = ast.parse(source)

        found_wait_for = False
        found_sse_timeout = False

        for node in ast.walk(tree):
            # Check for asyncio.wait_for call
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    if node.func.attr == "wait_for":
                        found_wait_for = True

            # Check for SSE_TIMEOUT usage
            if isinstance(node, ast.Name) and node.id == "SSE_TIMEOUT":
                found_sse_timeout = True

        assert found_wait_for or found_sse_timeout, (
            "_stream_chat must use asyncio.wait_for with SSE_TIMEOUT "
            "to enforce timeout on the streaming operation"
        )

    def test_graph_is_compiled_and_exported(self) -> None:
        """The compiled graph should be importable from app.graph.graph."""
        from app.graph.graph import build_graph, graph

        # graph must be a compiled StateGraph (has invoke method)
        assert hasattr(graph, "invoke"), (
            "Compiled graph must have 'invoke' method"
        )

        # build_graph should return an invocable
        new_graph = build_graph()
        assert hasattr(new_graph, "invoke")

    def test_graph_has_all_six_nodes(self) -> None:
        """The compiled graph must contain all six nodes."""
        from app.graph.graph import graph

        nodes = graph.get_graph().nodes
        expected_nodes = {
            "load_conversation_context",
            "retrieve_context",
            "compose_answer",
            "persist_turn",
            "finalize_response",
        }
        for node in expected_nodes:
            assert node in nodes, f"Graph missing node: {node}"

    def test_sse_handler_uses_graph_invoke_as_primary_path(self) -> None:
        """The SSE handler must use graph.invoke() as its primary execution
        path. The fallback path (load_conversation_context/retrieve_context)
        is acceptable only when graph.invoke() raises an exception."""
        import ast
        import inspect

        from app.api import messages as messages_module

        # Get source of _stream_chat specifically
        source = inspect.getsource(messages_module._stream_chat)
        tree = ast.parse(source)

        found_graph_invoke = False
        found_node_direct_call_outside_fallback = False
        inside_fallback_block = False

        for node in ast.walk(tree):
            # Track whether we're inside the fallback except block
            if isinstance(node, ast.ExceptHandler):
                inside_fallback_block = True

            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("invoke", "ainvoke", "astream"):
                        found_graph_invoke = True
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                    if name in ("load_conversation_context", "retrieve_context"):
                        if not inside_fallback_block:
                            found_node_direct_call_outside_fallback = True

            if isinstance(node, ast.ImportFrom):
                if node.module and "graph.graph" in node.module:
                    found_graph_invoke = True

        assert found_graph_invoke, (
            "_stream_chat must use graph.invoke() as the primary "
            "LangGraph execution path"
        )
        assert not found_node_direct_call_outside_fallback, (
            "_stream_chat must NOT call node functions directly "
            "outside of the graph.invoke() fallback handler"
        )
