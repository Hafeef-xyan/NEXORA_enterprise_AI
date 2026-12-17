import hashlib
import logging
import re
from pathlib import Path

import pymupdf

from app.rag.access import access_for_category
from app.rag.ingestion.chunker import CHUNKER_VERSION, PageText


logger = logging.getLogger(__name__)

# Resolve the NEXORA project root
PROJECT_ROOT = Path(__file__).resolve().parents[4]

DEFAULT_LIBRARY = PROJECT_ROOT / "knowledge_base" / "raw"
# Documents administrators upload in the app: uploads/<folder>/<file>.pdf.
# Kept apart from the provisioned library, which a document sync
# manages and may replace.
UPLOADS_PATH = PROJECT_ROOT / "knowledge_base" / "uploads"
UPLOADS_COLLECTION = "uploads"


def library_dir() -> Path:
    """The document library the indexer reads (settings.DOCUMENTS_LIBRARY_DIR)."""

    from app.core.config import settings

    configured = settings.DOCUMENTS_LIBRARY_DIR.strip()
    return Path(configured).resolve() if configured else DEFAULT_LIBRARY


def _pdfs(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return [
        path
        for path in folder.rglob("*")
        if path.is_file() and path.suffix.lower() == ".pdf"
    ]


def discover_pdf_files() -> list[Path]:
    """
    Discover all PDF files in the document library and the uploads
    folder. A full re-index removes whatever it doesn't find, so both
    must be here: leaving uploads out would drop them from the index.
    """

    library = library_dir()
    if not library.exists() and not UPLOADS_PATH.exists():
        raise FileNotFoundError(f"Document library not found: {library}")

    return sorted(_pdfs(library) + _pdfs(UPLOADS_PATH))


def relative_source_path(pdf_path: Path) -> str:
    """'nexora_internal/hr/x.pdf' for the library, 'uploads/hr/x.pdf'
    for an upload: the collection, then the folder, then the file."""

    if pdf_path.is_relative_to(UPLOADS_PATH):
        return f"{UPLOADS_COLLECTION}/{pdf_path.relative_to(UPLOADS_PATH).as_posix()}"
    return pdf_path.relative_to(library_dir()).as_posix()


def category_for(pdf_path: Path) -> str:
    """Folder under the collection, e.g. nexora_internal/<category>/x.pdf."""

    parts = relative_source_path(pdf_path).split("/")
    return parts[1] if len(parts) > 2 else "general"


def _render_table(rows: list[list[str | None]]) -> str:
    """Table rows as "label: value" lines.

    Plain text extraction prints a table as alternating cells on
    separate lines ("Office schedule" / "9:00 AM - 6:00 PM"), which
    search cannot connect. One line per pair keeps each value next to
    its label. The documents' tables have 2 or 4 columns (label/value
    pairs); anything else is joined with " | ".
    """

    lines = []

    for row in rows:
        cells = [" ".join((cell or "").split()) for cell in row]

        if len(cells) in (2, 4):
            lines.extend(
                f"{cells[i]}: {cells[i + 1]}"
                for i in range(0, len(cells), 2)
                if cells[i] or cells[i + 1]
            )
        elif any(cells):
            lines.append(" | ".join(cells))

    return "\n".join(lines)


# The documents' generator draws the rupee sign with a ZapfDingbats
# glyph whose character code is "I", so text extraction reads "₹3,00,000"
# as "I3,00,000" (and a model then read it as 13,00,000). Restore it, but
# only on pages that use that font and only before an amount.
_RUPEE_GLYPH_FONT = "ZapfDingbats"
_MISREAD_RUPEE = re.compile(r"(?<![A-Za-z0-9])I(?=\d{1,3}(?:,\d{2,3})+(?:\.\d+)?\b)")


def _uses_symbol_font(page: pymupdf.Page) -> bool:
    return any(_RUPEE_GLYPH_FONT in font[3] for font in page.get_fonts())


def restore_rupee_signs(text: str) -> str:
    return _MISREAD_RUPEE.sub("₹", text)


def page_text(page: pymupdf.Page) -> str:
    """Page text in reading order, with tables rendered by _render_table."""

    text = _page_text(page)
    if _uses_symbol_font(page):
        text = restore_rupee_signs(text)
    return text


def _page_text(page: pymupdf.Page) -> str:
    tables = page.find_tables().tables

    if not tables:
        return page.get_text()

    rects = [pymupdf.Rect(table.bbox) for table in tables]
    items: list[tuple[float, str]] = []

    for x0, y0, x1, y1, block_text, _, block_type in page.get_text("blocks"):
        if block_type != 0:
            continue

        block = pymupdf.Rect(x0, y0, x1, y1)
        inside_table = any(
            (block & rect).get_area() > 0.5 * block.get_area()
            for rect in rects
        )

        if not inside_table:
            items.append((y0, block_text.rstrip("\n")))

    for table, rect in zip(tables, rects):
        items.append((rect.y0, _render_table(table.extract())))

    items.sort(key=lambda item: item[0])

    return "\n".join(text for _, text in items) + "\n"


def document_fingerprint(pdf_path: Path) -> str:
    """Changes when the file or the chunking logic changes."""

    digest = hashlib.sha256(pdf_path.read_bytes())
    digest.update(CHUNKER_VERSION.encode())
    return digest.hexdigest()


def load_pdf(
    pdf_path: Path,
    fingerprint: str | None = None,
) -> tuple[list[PageText], dict]:
    """Page texts of one PDF and the metadata shared by all its chunks.

    Only the fields below are stored. PyMuPDF's own metadata includes
    absolute file paths of the machine that ran ingestion, which must
    not end up in the database or in answers.
    """

    category = category_for(pdf_path)
    access = access_for_category(category)

    with pymupdf.open(pdf_path) as pdf:
        pages = [
            PageText(page_number=index + 1, text=page_text(page))
            for index, page in enumerate(pdf)
        ]

    metadata = {
        "source_path": relative_source_path(pdf_path),
        "document_name": pdf_path.name,
        "category": category,
        "department": access.department,
        "access_level": access.access_level,
        "required_permission": access.required_permission,
        "document_hash": fingerprint or document_fingerprint(pdf_path),
        "total_pages": len(pages),
        "file_type": "pdf",
    }

    logger.info("Loaded %s (%d pages)", pdf_path.name, len(pages))

    return pages, metadata
