"""Section-aware chunking for NEXORA policy and SOP documents.

Each document becomes:

1. one overview chunk: title, document ID, owner, status, effective
   date, scope and purpose (the header table of the PDF);
2. one chunk per numbered section ("3. Approval workflow"), prefixed
   with "<document title> — <section heading>" so every chunk says what
   it is about, even when its text never names the document.

Before splitting, repeated page headers ("NEXORA | Internal Draft SOP /
Page 2") and the closing disclaimer are removed: they are identical in
every document and only add noise to search and answers.

Sections are found by their numbers, which must run 1, 2, 3, ... so a
numbered line inside a section is not taken for a heading. Very short
sections are merged into the next one; long ones are split with the
same prefix. A document without numbered sections falls back to plain
size-based splitting.
"""

import logging
import re
import uuid
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


logger = logging.getLogger(__name__)

# Part of every document's fingerprint: changing the chunking logic and
# bumping this re-ingests all documents on the next run.
CHUNKER_VERSION = "sections-v2-tables"

MAX_SECTION_CHARS = 1400
SPLIT_CHUNK_SIZE = 1000
SPLIT_CHUNK_OVERLAP = 150
MIN_SECTION_BODY_CHARS = 160

_PAGE_HEADER = re.compile(r"^\s*NEXORA \|[^\n]*\n\s*Page \d+\s*\n", re.MULTILINE)
_DISCLAIMER_STARTS = (
    "Administration and interpretation",
    "Policy acknowledgement:",
    "This is a proposed fictional",
)
_HEADING = re.compile(r"^(\d{1,2})\.\s+(\S.*)$", re.MULTILINE)
_DOC_ID = re.compile(r"\bNEXORA-[A-Z]+-[A-Z]+-\d+\b")

# Labels of the PDF header table, in either template.
_HEADER_LABELS = {
    "Document ID": "Document ID",
    "Version": "Version",
    "Policy Owner": "Owner",
    "Process Owner": "Owner",
    "Document Owner": "Owner",
    "Effective Date": "Effective date",
    "Applies To": "Applies to",
    "Applicable Locations": "Applies to",
    "Review": "Review",
    "Review Frequency": "Review",
    "Status": "Status",
    "Classification": "Classification",
    "Approval Authority": "Approval authority",
    "Purpose": "Purpose",
}


@dataclass(frozen=True)
class PageText:
    page_number: int
    text: str


def document_title(file_name: str) -> str:
    """Stock_Audit_SOP.pdf -> Stock Audit SOP."""

    stem = file_name.rsplit(".", 1)[0]
    return " ".join(stem.replace("_and_", " and ").split("_"))


def _clean_pages(pages: list[PageText]) -> tuple[str, list[tuple[int, int]]]:
    """Join pages without page headers. Returns text and (offset, page) starts."""

    parts = []
    starts = []
    offset = 0

    for page in pages:
        text = _PAGE_HEADER.sub("", page.text, count=1).strip("\n")
        starts.append((offset, page.page_number))
        parts.append(text)
        offset += len(text) + 1

    text = "\n".join(parts)

    cut = min(
        (text.find(marker) for marker in _DISCLAIMER_STARTS if marker in text),
        default=-1,
    )
    if cut >= 0:
        text = text[:cut]

    return text, starts


def _page_at(offset: int, starts: list[tuple[int, int]]) -> int:
    page = starts[0][1] if starts else 1
    for start, number in starts:
        if start <= offset:
            page = number
    return page


def _tidy(text: str) -> str:
    lines = [line.rstrip() for line in text.strip().splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _parse_header(header: str) -> dict[str, str]:
    """Label/value pairs from the header table.

    Tables arrive as "Label: value" lines (see loader.page_text); a
    label alone on its line takes the following lines as its value.
    """

    fields: dict[str, list[str]] = {}
    current: str | None = None

    for raw in header.splitlines():
        line = raw.strip()
        if not line:
            continue
        label, _, value = line.partition(": ")
        if label in _HEADER_LABELS and value:
            current = None
            fields.setdefault(_HEADER_LABELS[label], []).append(value)
        elif line in _HEADER_LABELS:
            current = _HEADER_LABELS[line]
            fields.setdefault(current, [])
        elif current:
            fields[current].append(line)

    parsed = {label: " ".join(values) for label, values in fields.items() if values}

    if "Document ID" not in parsed:
        match = _DOC_ID.search(header)
        if match:
            parsed["Document ID"] = match.group(0)

    return parsed


def _find_sections(body: str) -> list[tuple[int, int, str]]:
    """(start offset, number, heading) for headings numbered 1, 2, 3, ..."""

    sections = []
    expected = 1

    for match in _HEADING.finditer(body):
        if int(match.group(1)) == expected:
            sections.append((match.start(), expected, match.group(2).strip()))
            expected += 1

    return sections


def _split_long(text: str) -> list[str]:
    if len(text) <= MAX_SECTION_CHARS:
        return [text]

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=SPLIT_CHUNK_SIZE,
        chunk_overlap=SPLIT_CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return splitter.split_text(text)


def chunk_document(
    pages: list[PageText],
    base_metadata: dict,
) -> list[Document]:
    """Split one document into an overview chunk and section chunks."""

    title = document_title(base_metadata["document_name"])
    text, page_starts = _clean_pages(pages)

    sections = _find_sections(text)
    header_end = sections[0][0] if sections else 0
    header = _parse_header(text[:header_end])

    pieces: list[tuple[str, str, int]] = []  # (section label, body, offset)

    # Overview chunk from the header table.
    overview_lines = [f"{label}: {value}" for label, value in header.items() if label != "Purpose"]
    if header.get("Purpose"):
        overview_lines.append(f"Purpose: {header['Purpose']}")
    if overview_lines:
        pieces.append(("Document overview", "\n".join(overview_lines), 0))

    if sections:
        bounds = [start for start, _, _ in sections] + [len(text)]
        # A short section is carried into the next one. carry holds
        # (label, text with headings, offset) of what was carried.
        carry: tuple[str, str, int] | None = None

        for index, (start, number, heading) in enumerate(sections):
            raw = _tidy(text[start:bounds[index + 1]])
            # Drop the heading line itself; it goes into the prefix.
            body = raw.split("\n", 1)[1].strip() if "\n" in raw else ""
            label = f"{number}. {heading}"
            with_heading = f"{label}\n{body}"

            if carry:
                carry_label, carry_text, start = carry
                label = f"{carry_label}; {label}"
                # A merged chunk keeps every heading inside its text.
                body = with_heading = f"{carry_text}\n\n{with_heading}"
                carry = None

            is_last = index == len(sections) - 1
            if len(body) < MIN_SECTION_BODY_CHARS and not is_last:
                carry = (label, with_heading, start)
                continue

            pieces.append((label, body, start))
    else:
        body = _tidy(text[header_end:])
        if body:
            pieces.append(("Content", body, header_end))

    chunks: list[Document] = []

    for label, body, offset in pieces:
        if not body.strip():
            continue

        prefix = f"{title} — {label}"
        for part in _split_long(body):
            chunk_index = len(chunks)
            chunks.append(
                Document(
                    page_content=f"{prefix}\n{part.strip()}",
                    metadata={
                        **base_metadata,
                        "document_title": title,
                        "section": label,
                        "page_number": _page_at(offset, page_starts),
                        "chunk_index": chunk_index,
                        "chunk_id": str(
                            uuid.uuid5(
                                uuid.NAMESPACE_URL,
                                f"{base_metadata['source_path']}:{chunk_index}",
                            )
                        ),
                        "chunk_size": len(part),
                    },
                )
            )

    logger.info(
        "%s: %d sections -> %d chunks",
        base_metadata["document_name"],
        len(sections),
        len(chunks),
    )

    return chunks
