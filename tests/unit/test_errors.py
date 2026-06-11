"""Unit tests for error handling and structured error responses."""

from __future__ import annotations


class TestErrorCodes:
    """Error codes should be distinct and well-structured."""

    def test_error_response_structure(self) -> None:
        """Error responses should follow {error: {code, message}} format."""
        from app.core.errors import AppError, error_response

        err = AppError(code="TEST_ERROR", message="Something went wrong", status_code=400)
        resp = error_response(err)

        assert resp["error"]["code"] == "TEST_ERROR"
        assert resp["error"]["message"] == "Something went wrong"

    def test_error_response_does_not_leak_internals(self) -> None:
        """Error responses should not include stack traces or internal details."""
        from app.core.errors import AppError, error_response

        err = AppError(
            code="INTERNAL_ERROR",
            message="An unexpected error occurred",
            status_code=500,
        )
        resp = error_response(err)

        # Only code and message should be present
        assert set(resp["error"].keys()) == {"code", "message"}
        # No stack trace, no file path
        error_str = str(resp)
        assert "Traceback" not in error_str
        assert ".py" not in str(resp.get("error", {}))

    def test_all_error_codes_defined(self) -> None:
        """All required error codes should be defined."""
        from app.core.errors import ERROR_CODES

        expected_codes = {
            "EMBEDDING_NOT_READY",
            "DOCUMENT_DUPLICATE",
            "FILE_TOO_LARGE",
            "INVALID_FILE_TYPE",
            "MODEL_NOT_FOUND",
            "OLLAMA_UNREACHABLE",
            "DOCUMENT_NOT_FOUND",
            "CONVERSATION_NOT_FOUND",
            "JOB_NOT_FOUND",
            "INVALID_PAGE_SIZE",
            "INTERNAL_ERROR",
            "DOCUMENT_SCANNED",
            "UUID_INVALID",
        }
        for code in expected_codes:
            assert code in ERROR_CODES, f"Missing error code: {code}"

    def test_app_error_status_code(self) -> None:
        """AppError should carry the correct HTTP status code."""
        from app.core.errors import AppError

        err = AppError(
            code="OLLAMA_UNREACHABLE",
            message="Ollama is not reachable",
            status_code=502,
        )
        assert err.status_code == 502

    def test_error_response_no_stack_trace(self) -> None:
        """Even on unexpected errors, no stack trace should leak."""
        from app.core.errors import error_response, internal_error

        # Simulate an internal error from an exception
        try:
            raise ValueError("secret internal detail")
        except ValueError as e:
            resp = error_response(internal_error(e))

        assert resp["error"]["code"] == "INTERNAL_ERROR"
        assert "secret" not in resp["error"]["message"]
        assert "ValueError" not in resp["error"]["message"]
        assert "Traceback" not in str(resp)
