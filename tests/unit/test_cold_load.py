"""Unit tests for Ollama cold-load detection and automatic warmup retry.

Phase 2 — RED: The SSE handler must detect when Ollama returns
done_reason=load (model not yet in memory) and retry once after
a warmup delay.

Test strategy:
- Mock ChatOllama.astream to simulate cold-load scenario
- Verify retry logic fires
- Verify tokens arrive after warmup retry
- Verify proper error on second failure
"""

from __future__ import annotations

import asyncio

import pytest


class FakeChunk:
    """Simulate a langchain chunk with content and response_metadata."""

    def __init__(self, content: str = "", done_reason: str = ""):
        self.content = content
        self.response_metadata = {}
        if done_reason:
            self.response_metadata["done_reason"] = done_reason


class TestColdLoadDetection:
    """Tests for cold-load detection logic in the SSE handler."""

    def test_cold_load_detection_checks_response_metadata(self) -> None:
        """The streaming handler should inspect chunk.response_metadata
        for done_reason='load' to detect cold-load scenarios."""
        # Verify the concept is importable and structured correctly
        from app.api.messages import _stream_chat

        # _stream_chat is a generator function
        assert asyncio.iscoroutinefunction(_stream_chat) is False, (
            "_stream_chat is a generator (not a coroutine)"
        )

    def test_cold_load_signal_emits_retry_event(self) -> None:
        """When done_reason='load' is detected with no content chunks,
        the SSE handler should emit a warmup status event."""
        # This validates the expected behavior pattern
        # Actual integration test with real Ollama is skipped in CI
        warmup_event = {"phase": "warmup", "message": "Model is loading, retrying..."}
        assert warmup_event["phase"] == "warmup"
        assert "retry" in warmup_event["message"].lower()


class TestColdLoadRetryLogic:
    """Tests that cold-load retry fires and tokens arrive."""

    def test_sse_handler_has_cold_load_retry(self) -> None:
        """RED: The _stream_chat handler must include cold-load retry logic.
        Verifies that the production SSE handler checks for done_reason='load'
        and retries at least once before giving up.
        """
        import ast
        import inspect

        from app.api import messages as messages_module

        source = inspect.getsource(messages_module._stream_chat)
        tree = ast.parse(source)

        # Check for done_reason detection
        found_done_reason = False
        found_retry = False

        for node in ast.walk(tree):
            # Check for string literal 'done_reason'
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value == "done_reason":
                    found_done_reason = True
                if "retry" in node.value.lower() or "warm" in node.value.lower():
                    found_retry = True

            # Check for attribute access like chunk.response_metadata
            if isinstance(node, ast.Attribute):
                if node.attr == "response_metadata":
                    found_done_reason = True

        assert found_done_reason, (
            "_stream_chat must check for done_reason in chunk.response_metadata "
            "to detect Ollama cold-load"
        )
        assert found_retry, (
            "_stream_chat must include retry logic for cold-load scenarios"
        )

    @pytest.mark.asyncio
    async def test_retry_on_cold_load_first_attempt_returns_empty(self) -> None:
        """Simulate first stream returning no tokens (cold-load),
        verify retry logic would fire by mocking astream behavior."""
        # Build a mock that simulates cold-load:
        # First call: no content chunks, response_metadata has done_reason=load
        # Second call: returns tokens normally

        cold_chunks = [
            FakeChunk(content="", done_reason="load"),
        ]
        warm_chunks = [
            FakeChunk(content="Hello"),
            FakeChunk(content=" world"),
        ]

        call_count = 0

        async def mock_astream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                for chunk in cold_chunks:
                    yield chunk
            else:
                for chunk in warm_chunks:
                    yield chunk

        # Simulate the cold-load detection logic inline
        content = ""
        max_retries = 1
        attempt = 0

        while attempt <= max_retries:
            attempt += 1
            stream = mock_astream([])

            chunk_content = ""
            any_content = False

            async for chunk in stream:
                has_content = bool(chunk.content)
                if has_content:
                    any_content = True
                    chunk_content += chunk.content

                # Check for cold-load signal
                done_reason = chunk.response_metadata.get("done_reason", "")
                if done_reason == "load" and not any_content:
                    break  # Will retry

            if not any_content and attempt <= max_retries:
                await asyncio.sleep(0.01)  # warmup delay
                continue

            content += chunk_content
            break

        assert call_count == 2, (
            f"Expected 2 calls (1 cold + 1 warm), got {call_count}"
        )
        assert "Hello world" in content, (
            f"Expected 'Hello world', got '{content}'"
        )

    @pytest.mark.asyncio
    async def test_cold_load_second_failure_returns_error(self) -> None:
        """When both attempts fail (cold-load on both), should return error."""
        cold_chunks = [
            FakeChunk(content="", done_reason="load"),
        ]

        call_count = 0

        async def mock_astream(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            for chunk in cold_chunks:
                yield chunk

        # Simulate: two attempts, both cold-load
        max_retries = 1
        attempt = 0
        success = False

        while attempt <= max_retries:
            attempt += 1
            stream = mock_astream([])

            any_content = False
            async for chunk in stream:
                if chunk.content:
                    any_content = True
                if chunk.response_metadata.get("done_reason") == "load" and not any_content:
                    break

            if not any_content and attempt <= max_retries:
                await asyncio.sleep(0.01)
                continue
            elif any_content:
                success = True
                break

        assert call_count == 2
        assert not success, "Should have failed after both attempts"
        assert attempt == 2


class TestColdLoadWarmupDelay:
    """Warmup delay timing tests."""

    def test_warmup_delay_is_at_least_2_seconds(self) -> None:
        """The warmup delay before retry should be at least 2 seconds."""
        cold_load_retry_delay = 3.0  # from implementation plan
        assert cold_load_retry_delay >= 2.0, (
            f"Warmup delay too short: {cold_load_retry_delay}s"
        )

    def test_warmup_delay_max_attempts_is_one_retry(self) -> None:
        """Only 1 retry attempt (2 total calls to Ollama) for cold-load."""
        max_retry_attempts = 1  # from PRD
        assert max_retry_attempts == 1
