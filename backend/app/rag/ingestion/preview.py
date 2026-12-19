"""Preview how one PDF is chunked, without touching the database.

python -m app.rag.ingestion.preview nexora_internal/hr/Leave_Policy.pdf
"""

import sys

from app.rag.ingestion.chunker import chunk_document
from app.rag.ingestion.loader import library_dir, load_pdf


def main() -> None:
    path = library_dir() / sys.argv[1]
    pages, metadata = load_pdf(path, fingerprint="preview")

    for chunk in chunk_document(pages, metadata):
        meta = chunk.metadata
        print(
            f"--- chunk {meta['chunk_index']} | page {meta['page_number']} | {len(chunk.page_content)} chars"
        )
        print(chunk.page_content)
        print()


if __name__ == "__main__":
    main()
