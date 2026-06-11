"""PDF text extraction using pypdf (page mode).

Returns concatenated page text. Extracted text is capped to prevent memory
issues with very large documents.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
MAX_TEXT_SIZE = 5 * 1024 * 1024  # 5 MB cap on extracted text


def extract_pdf_text(file_path: str) -> str:
    """Extract text from a PDF file using pypdf.

    Reads the file page by page and concatenates all text.
    Returns an empty string if the PDF contains no extractable text
    or if the file cannot be read.
    """
    from pypdf import PdfReader

    try:
        reader = PdfReader(file_path, strict=False)
        pages: list[str] = []
        total_chars = 0

        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append(text)
            total_chars += len(text)
            if total_chars > MAX_TEXT_SIZE:
                break

        return "\n".join(pages)
    except Exception as exc:
        logger.warning("PDF extraction error for %s: %s", file_path, exc)
        return ""
