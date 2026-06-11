"""Verification tests for broader file type support (Bug 9).

These tests document the supported file types and their validation rules.
Integration tests for actual upload are in tests/integration/.
"""

from __future__ import annotations

import hashlib

import pytest


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class TestFileTypeValidation:
    """Bug 9: The upload endpoint accepts PDF, DOCX, XLSX, PPTX, TXT, MD, HTML, CSV."""

    def test_all_supported_types_registered(self) -> None:
        """All 8 file types should have loader registrations."""
        from app.services.deduplication import SUPPORTED_TYPES

        expected_types = {"pdf", "docx", "xlsx", "pptx", "txt", "md", "html", "csv"}
        actual_types = set(SUPPORTED_TYPES.keys())
        assert actual_types == expected_types, f"Missing types: {expected_types - actual_types}"

    def test_get_file_type_recognizes_all_extensions(self) -> None:
        """get_file_type should recognize all supported extensions."""
        from app.services.deduplication import get_file_type

        assert get_file_type("test.pdf") == "pdf"
        assert get_file_type("test.docx") == "docx"
        assert get_file_type("test.xlsx") == "xlsx"
        assert get_file_type("test.pptx") == "pptx"
        assert get_file_type("test.txt") == "txt"
        assert get_file_type("test.md") == "md"
        assert get_file_type("test.html") == "html"
        assert get_file_type("test.htm") == "html"
        assert get_file_type("test.csv") == "csv"

    def test_get_file_type_rejects_unknown(self) -> None:
        """Unknown extensions should return None."""
        from app.services.deduplication import get_file_type

        assert get_file_type("test.exe") is None
        assert get_file_type("test.xyz") is None

    def test_legacy_formats_identified(self) -> None:
        """Legacy .doc, .xls, .ppt should be in the rejection list."""
        from app.services.deduplication import LEGACY_FORMATS

        assert ".doc" in LEGACY_FORMATS
        assert ".xls" in LEGACY_FORMATS
        assert ".ppt" in LEGACY_FORMATS

    def test_validate_file_upload_accepts_txt(self) -> None:
        """Plain text files should pass validation."""
        from app.services.deduplication import validate_file_upload

        type_key = validate_file_upload(
            filename="notes.txt",
            content_type="text/plain",
            file_content=b"Hello world\n",
            file_size=100,
        )
        assert type_key == "txt"

    def test_validate_file_upload_accepts_md(self) -> None:
        """Markdown files should pass validation."""
        from app.services.deduplication import validate_file_upload

        type_key = validate_file_upload(
            filename="README.md",
            content_type="text/markdown",
            file_content=b"# Hello\n",
            file_size=100,
        )
        assert type_key == "md"

    def test_validate_file_upload_rejects_legacy_doc(self) -> None:
        """Legacy .doc files should be rejected."""
        from app.core.errors import AppError
        from app.services.deduplication import validate_file_upload

        with pytest.raises(AppError) as exc_info:
            validate_file_upload(
                filename="legacy.doc",
                content_type="application/msword",
                file_content=b"\xd0\xcf\x11\xe0",
                file_size=100,
            )
        assert exc_info.value.status_code == 415

    def test_loader_registry_has_all_types(self) -> None:
        """All supported types should have loaders registered."""
        from app.loaders import _LOADER_REGISTRY

        expected_types = {"pdf", "docx", "xlsx", "pptx", "html", "md", "txt", "csv"}
        for t in expected_types:
            assert t in _LOADER_REGISTRY, f"Missing loader for {t}"

    def test_csv_injection_sanitized(self) -> None:
        """CSV cells starting with =, +, -, @ should be prefixed with single quote."""
        from app.loaders import _sanitize_csv_cell

        assert _sanitize_csv_cell("=SUM(A1:A10)") == "'=SUM(A1:A10)"
        assert _sanitize_csv_cell("+command") == "'+command"
        assert _sanitize_csv_cell("-command") == "'-command"
        assert _sanitize_csv_cell("@import") == "'@import"
        assert _sanitize_csv_cell("normal") == "normal"
        assert _sanitize_csv_cell("") == ""
