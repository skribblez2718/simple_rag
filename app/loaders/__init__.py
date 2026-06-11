"""Document loader registry.

Provides a unified interface for extracting text from all supported file types:
- PDF (pypdf)
- DOCX (python-docx)
- XLSX (openpyxl)
- PPTX (python-pptx)
- HTML/HTM (BeautifulSoup)
- MD (plain text with stripping)
- TXT (plain text)
- CSV (rows joined with newlines, CSV injection sanitized)

Loaders are registered by their type key so new types can be added without
modifying the rest of the system.
"""

from __future__ import annotations

import csv
import logging
import re

logger = logging.getLogger(__name__)

MAX_TEXT_SIZE = 5 * 1024 * 1024  # 5 MB cap on extracted text


# ---------------------------------------------------------------------------
# Loader registry
# ---------------------------------------------------------------------------

_LOADER_REGISTRY: dict[str, callable] = {}


def register_loader(type_key: str):
    """Decorator to register a loader function for a given file type."""
    def decorator(func):
        _LOADER_REGISTRY[type_key] = func
        return func
    return decorator


def extract_text_from_file(file_path: str, type_key: str | None = None) -> str:
    """Extract text from a file using the appropriate loader.

    If *type_key* is not provided, it is inferred from the file extension.
    Returns the extracted text, or empty string on failure.
    """
    if type_key is None:
        import os

        from app.services.deduplication import get_file_type
        filename = os.path.basename(file_path)
        type_key = get_file_type(filename) or "txt"

    loader = _LOADER_REGISTRY.get(type_key)
    if loader is None:
        logger.warning("No loader registered for type %s, trying fallback", type_key)
        return _fallback_text_extract(file_path)

    try:
        text = loader(file_path)
        if len(text) > MAX_TEXT_SIZE:
            text = text[:MAX_TEXT_SIZE]
        return text
    except Exception as exc:
        logger.warning("Loader for %s failed on %s: %s", type_key, file_path, exc)
        return ""


# ---------------------------------------------------------------------------
# Per-type loaders
# ---------------------------------------------------------------------------


@register_loader("pdf")
def _load_pdf(file_path: str) -> str:
    """Extract text from PDF using pypdf (page mode)."""
    from pypdf import PdfReader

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


@register_loader("docx")
def _load_docx(file_path: str) -> str:
    """Extract text from DOCX using python-docx."""
    from docx import Document

    doc = Document(file_path)
    paragraphs = []
    for para in doc.paragraphs:
        if para.text.strip():
            paragraphs.append(para.text)
    return "\n".join(paragraphs)


@register_loader("xlsx")
def _load_xlsx(file_path: str) -> str:
    """Extract text from XLSX — one section per sheet, rows joined with newlines."""
    from openpyxl import load_workbook

    wb = load_workbook(file_path, read_only=True, data_only=True)
    sheets_text: list[str] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = []
        for row in ws.iter_rows(values_only=True):
            # Convert non-string cells to strings, skip None
            values = [str(cell) if cell is not None else "" for cell in row]
            row_text = "\t".join(values).strip()
            if row_text:
                rows.append(row_text)

        if rows:
            sheets_text.append(f"--- Sheet: {sheet_name} ---\n" + "\n".join(rows))

    wb.close()
    return "\n\n".join(sheets_text)


@register_loader("pptx")
def _load_pptx(file_path: str) -> str:
    """Extract text from PPTX — one section per slide."""
    from pptx import Presentation

    prs = Presentation(file_path)
    slides_text: list[str] = []

    for i, slide in enumerate(prs.slides, 1):
        shapes_text = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = paragraph.text.strip()
                    if text:
                        shapes_text.append(text)

        if shapes_text:
            slides_text.append(f"--- Slide {i} ---\n" + "\n".join(shapes_text))

    return "\n\n".join(slides_text)


@register_loader("html")
def _load_html(file_path: str) -> str:
    """Extract text from HTML — strips tags, scripts, and styles."""
    from bs4 import BeautifulSoup

    with open(file_path, encoding="utf-8", errors="replace") as f:
        html_content = f.read()

    soup = BeautifulSoup(html_content, "html.parser")

    # Remove script and style elements
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()

    # Get text
    text = soup.get_text(separator="\n")

    # Clean up whitespace
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


@register_loader("md")
def _load_md(file_path: str) -> str:
    """Extract text from Markdown — strip formatting but keep content."""
    with open(file_path, encoding="utf-8", errors="replace") as f:
        content = f.read()

    # Strip common markdown formatting while keeping text
    # Remove code blocks (``` ... ```)
    content = re.sub(r'```[\s\S]*?```', '', content)
    # Remove inline code
    content = re.sub(r'`([^`]*)`', r'\1', content)
    # Remove images
    content = re.sub(r'!\[.*?\]\(.*?\)', '', content)
    # Convert links to just text
    content = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', content)
    # Remove heading markers
    content = re.sub(r'^#{1,6}\s+', '', content, flags=re.MULTILINE)
    # Remove bold/italic markers
    content = re.sub(r'\*\*([^*]*)\*\*', r'\1', content)
    content = re.sub(r'\*([^*]*)\*', r'\1', content)
    content = re.sub(r'__([^_]*)__', r'\1', content)
    content = re.sub(r'_([^_]*)_', r'\1', content)
    # Remove horizontal rules
    content = re.sub(r'^[-*_]{3,}\s*$', '', content, flags=re.MULTILINE)
    # Remove blockquote markers
    content = re.sub(r'^>\s?', '', content, flags=re.MULTILINE)
    # Remove list markers
    content = re.sub(r'^[\s]*[-*+]\s', '', content, flags=re.MULTILINE)
    content = re.sub(r'^[\s]*\d+\.\s', '', content, flags=re.MULTILINE)

    lines = [line.strip() for line in content.splitlines() if line.strip()]
    return "\n".join(lines)


@register_loader("txt")
def _load_txt(file_path: str) -> str:
    """Extract text from plain text file."""
    with open(file_path, encoding="utf-8", errors="replace") as f:
        return f.read()


@register_loader("csv")
def _load_csv(file_path: str) -> str:
    """Extract text from CSV — rows joined with newlines.

    CSV injection prevention: cells starting with =, +, -, @ are prefixed with
    a single quote to prevent formula injection when viewed in spreadsheet apps.
    """
    with open(file_path, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        rows = []
        for row in reader:
            sanitized = [_sanitize_csv_cell(cell) for cell in row]
            rows.append(", ".join(sanitized))

    return "\n".join(rows)


def _sanitize_csv_cell(cell: str) -> str:
    """Prevent CSV injection for cells starting with dangerous characters."""
    if cell and cell[0] in "=+-@":
        return "'" + cell
    return cell


def _fallback_text_extract(file_path: str) -> str:
    """Fallback: try to read the file as text."""
    try:
        with open(file_path, encoding="utf-8", errors="replace") as f:
            return f.read()[:MAX_TEXT_SIZE]
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Backward compatibility
# ---------------------------------------------------------------------------


def extract_pdf_text(file_path: str) -> str:
    """Legacy PDF extraction — delegates to the loader registry."""
    return _load_pdf(file_path)
