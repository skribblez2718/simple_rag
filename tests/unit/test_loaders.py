"""Unit tests for PDF loading and text extraction."""

from __future__ import annotations

import tempfile
from pathlib import Path


class TestPDFLoader:
    """PyPDFLoader page-mode extraction."""

    def test_extract_text_from_pdf_returns_string(self) -> None:
        """PyPDF should extract text as a non-None string."""
        from app.loaders.pdf import extract_pdf_text

        # Create a minimal valid PDF with extractable text
        pdf_path = _create_text_pdf("Hello, world! This is page 1.")
        try:
            result = extract_pdf_text(str(pdf_path))
            assert isinstance(result, str)
            assert "Hello, world!" in result
        finally:
            pdf_path.unlink(missing_ok=True)

    def test_extract_text_from_scanned_pdf_returns_empty(self) -> None:
        """A PDF with no extractable text should return an empty string."""
        from app.loaders.pdf import extract_pdf_text

        # Create an image-only (minimal) PDF with no text
        pdf_path = _create_minimal_empty_pdf()
        try:
            result = extract_pdf_text(str(pdf_path))
            # Scanned PDF has no extractable text → empty
            assert result == "" or result.strip() == ""
        finally:
            pdf_path.unlink(missing_ok=True)

    def test_extract_text_handles_missing_file(self) -> None:
        """A nonexistent file should return empty string (graceful)."""
        from app.loaders.pdf import extract_pdf_text

        result = extract_pdf_text("/tmp/nonexistent_pdf_for_test.pdf")
        assert isinstance(result, str)
        assert result == ""


# ---------------------------------------------------------------------------
# PDF generation helpers
# ---------------------------------------------------------------------------


def _create_text_pdf(text: str) -> Path:
    """Create a minimal PDF with extractable text."""
    fd, path_str = tempfile.mkstemp(suffix=".pdf")
    path = Path(path_str)

    # Build a proper PDF with a text content stream that pypdf can extract
    text_bytes = text.encode("ascii", errors="replace")
    content_stream = (
        b"BT /F1 12 Tf 100 700 Td (" + text_bytes + b") Tj ET"
    )

    pdf = _build_pdf_with_content(content_stream)
    path.write_bytes(pdf)
    return path


def _build_pdf_with_content(stream: bytes) -> bytes:
    """Build a minimal PDF around a content stream."""
    # Object references
    # 1: Catalog, 2: Pages, 3: Page, 4: Content stream
    stream_len = len(stream)
    font_resource = (
        b"<</Font<</F1<</Type/Font/Subtype/Type1"
        b"/BaseFont/Helvetica>>>>>>"
    )
    pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R"
        b"/Contents 4 0 R/Resources" + font_resource + b">>endobj\n"
        b"4 0 obj<</Length " + str(stream_len).encode() + b">>stream\n"
        + stream + b"\nendstream\nendobj\n"
        b"xref\n0 5\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"0000000257 00000 n \n"
        b"trailer<</Size 5/Root 1 0 R>>\n"
        b"startxref\n"
        b"369\n"
        b"%%EOF"
    )
    return pdf


def _create_minimal_empty_pdf() -> Path:
    """Create a minimal valid PDF with no text content."""
    fd, path_str = tempfile.mkstemp(suffix=".pdf")
    path = Path(path_str)

    pdf_bytes = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 612 792]/Parent 2 0 R/Resources<<>>>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
        b"0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n190\n%%EOF"
    )
    path.write_bytes(pdf_bytes)
    return path
