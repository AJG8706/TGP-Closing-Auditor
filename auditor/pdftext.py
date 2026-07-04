"""Per-page PDF text extraction with scanned-page detection.

Used by the ingestion step so every extracted field can cite a real page
number. If a PDF yields (almost) no text, it is marked unreadable — the audit
then flags it "couldn't read, needs manual review" instead of guessing.

Requires pypdf (pip install pypdf). Kept optional so the engine/UI run
without it when text was ingested some other way.
"""

from __future__ import annotations

import json
from pathlib import Path

MIN_CHARS_PER_DOC = 200  # below this across all pages -> treat as scanned/unreadable


def extract_pages(pdf_path: str | Path) -> dict:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # pragma: no cover
        raise SystemExit(
            "pypdf is required for PDF text extraction: pip install pypdf"
        ) from e

    pdf_path = Path(pdf_path)
    reader = PdfReader(str(pdf_path))
    pages = []
    total_chars = 0
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        total_chars += len(text.strip())
        pages.append({"page": i, "text": text})
    return {
        "file": pdf_path.name,
        "num_pages": len(pages),
        "total_chars": total_chars,
        "readable": total_chars >= MIN_CHARS_PER_DOC,
        "pages": pages,
    }


def save_pages(result: dict, out_path: str | Path) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)


def load_pages(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
