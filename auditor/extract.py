"""Assisted extraction: document classification + regex prefill of fields.

This is deliberately *assisted*, not blind auto-parse: everything produced
here is tagged status="extracted" with a source page and quote, and must be
confirmed or corrected by a human in the review screen (or by the operator in
chat) before the report is treated as final. Values that can't be found are
left absent so the engine raises a data-gap flag instead of guessing.

Input format: the per-page JSON written by pdftext.py
  {"file": ..., "readable": bool, "pages": [{"page": 1, "text": "..."}]}
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import schema
from .schema import OPTIONAL_FIELDS, REQUIRED_FIELDS

# ---------------------------------------------------------------------------
# classification
# ---------------------------------------------------------------------------

_CLASSIFIERS = [
    # (doc_type, title-ish patterns searched on page 1 first, then whole doc)
    ("loan_application", [r"uniform residential loan application", r"\bURLA\b", r"form\s*1003"]),
    ("servicing_agreement", [r"(?:loan\s+)?servicing agreement"]),
    ("qm_report", [r"qualified mortgage", r"\bQM\s+(?:report|analysis|findings)", r"ability[- ]to[- ]repay"]),
    ("deed_of_trust", [r"deed of trust"]),
    ("warranty_deed", [r"(?:general|special)?\s*warranty deed"]),
    ("promissory_note", [r"promissory note", r"for value received.{0,200}promise to pay"]),
    ("homestead_affidavit", [r"homestead.{0,60}affidavit", r"affidavit.{0,60}homestead",
                             r"(?:non-?homestead|occupancy) affidavit"]),
    ("title_commitment", [r"commitment for title insurance"]),
]


def classify(pages_doc: dict) -> tuple[str, str, str]:
    """Return (doc_type, confidence, evidence)."""
    pages = pages_doc.get("pages", [])
    if not pages:
        return "other", "low", "no text"
    first = pages[0]["text"].lower()
    full = "\n".join(p["text"] for p in pages).lower()

    # Closing Disclosures first — then buyer vs seller variant.
    if re.search(r"closing disclosure", first) or re.search(r"closing disclosure", full):
        has_loan_terms = bool(re.search(r"loan terms", full)) and bool(re.search(r"projected payments", full))
        seller_only = bool(re.search(r"seller'?s transaction", full)) and not has_loan_terms
        if seller_only:
            return "seller_cd", "high", 'contains "Closing Disclosure" + seller transaction, no Loan Terms section'
        if has_loan_terms:
            return "buyer_cd", "high", 'contains "Closing Disclosure" + Loan Terms/Projected Payments'
        return "buyer_cd", "low", 'contains "Closing Disclosure" (buyer/seller variant unclear — confirm)'

    # Title-page matches beat whole-document matches (a Warranty Deed with
    # vendor's lien mentions the deed of trust in passing, and vice versa).
    head = first[:800]
    for doc_type, patterns in _CLASSIFIERS:
        for pat in patterns:
            if re.search(pat, head, re.S):
                return doc_type, "high", f'page-1 heading matches "{pat}"'
    for doc_type, patterns in _CLASSIFIERS:
        for pat in patterns:
            m = re.search(pat, full, re.S)
            if m:
                return doc_type, "medium", f'body matches "{pat}" (not in page-1 heading — confirm)'
    return "other", "low", "no classifier matched — classify manually"


# ---------------------------------------------------------------------------
# field extraction
# ---------------------------------------------------------------------------

def _search(pages: list[dict], pattern: str, flags=re.I) -> tuple[int, re.Match, str] | None:
    for p in pages:
        m = re.search(pattern, p["text"], flags)
        if m:
            line_start = p["text"].rfind("\n", 0, m.start()) + 1
            line_end = p["text"].find("\n", m.end())
            if line_end == -1:
                line_end = min(len(p["text"]), m.end() + 120)
            quote = p["text"][line_start:line_end].strip()[:300]
            return p["page"], m, quote
    return None


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip(" .,;:")


_DATE_TAIL = r"((?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+day\s+of\s+[A-Za-z]+,?\s+\d{4}|[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"

_EXTRACTORS: dict[str, list[str]] = {
    "property_address": [
        r"Property(?:\s+Address)?\s*:?\s*(\d{1,6}[^\n]{5,80})",
        r"Subject Property\s*:?\s*(\d{1,6}[^\n]{5,80})",
        r"commonly known as\s*:?\s*([^\n]{8,90})",
    ],
    "borrower_names": [
        r"Borrower\(s\)?\s*:?\s*([A-Z][^\n]{2,70})",
        r"Borrowers?\s*:?\s+([A-Z][^\n]{2,70})",
        r"Grantee\s*:?\s*([A-Z][^\n]{2,70})",
        r"Buyer\s*:?\s*([A-Z][^\n]{2,70})",
        r"FOR VALUE RECEIVED,?\s+([A-Z][^\n(]{2,60}?)\s*(?:\(|promises)",
    ],
    "lender_name": [
        r"Lender\s*:?\s+([A-Z][^\n]{2,80})",
        r"Payee\s*:?\s*([A-Z][^\n]{2,80})",
        r"Mortgagee\s*:?\s*([A-Z][^\n]{2,80})",
        r"pay to the order of\s+([A-Z][^\n,]{2,80})",
    ],
    "seller_name": [
        r"Seller\s*:?\s+([A-Z][^\n]{2,80})",
        r"Grantor\s*:?\s*([A-Z][^\n]{2,80})",
    ],
    "servicer_name": [
        r"Servicer\s*:?\s*([A-Z][^\n]{2,80})",
        r"servicing (?:will be|is) (?:performed|provided) by\s+([A-Z][^\n,]{2,80})",
    ],
    "sale_price": [
        r"Sale Price(?:\s+of\s+(?:the\s+)?Property)?\s*:?\s*\$?\s*([\d,]+(?:\.\d{2})?)",
        r"Contract (?:Sales? )?Price\s*:?\s*\$?\s*([\d,]+(?:\.\d{2})?)",
        r"Purchase Price\s*:?\s*\$?\s*([\d,]+(?:\.\d{2})?)",
    ],
    "loan_amount": [
        r"Loan Amount\s*:?\s*\$?\s*([\d,]+(?:\.\d{2})?)",
        r"principal (?:sum|amount) of[^$\n]{0,120}\$\s*([\d,]+(?:\.\d{2})?)",
        r"original principal (?:balance|amount)[^$\n]{0,60}\$\s*([\d,]+(?:\.\d{2})?)",
    ],
    "principal_words": [
        r"([A-Za-z][A-Za-z\- ]*(?:HUNDRED|THOUSAND|MILLION|Hundred|Thousand|Million)[A-Za-z\- ]*(?:AND|and)\s+(?:\d{1,2}|No|NO|no|XX|xx)/100\s+(?:DOLLARS|Dollars))",
        r"([A-Za-z][A-Za-z\- ]*(?:HUNDRED|THOUSAND|MILLION|Hundred|Thousand|Million)[A-Za-z\- ]*(?:DOLLARS|Dollars))",
    ],
    "down_payment": [
        r"Down Payment\s*:?\s*\$?\s*([\d,]+(?:\.\d{2})?)",
    ],
    "interest_rate": [
        r"Interest Rate\s*:?\s*([\d.]+)\s*%",
        r"rate of\s+([\d.]+)\s*%(?:\s*per annum)?",
        r"([\d.]+)\s*%\s*per annum",
    ],
    "term_months": [
        r"(?:Loan )?Term\s*:?\s*(\d{2,3})\s*month",
        r"(\d{2,3})\s+monthly (?:payments|installments)",
        r"Term\s*:?\s*(\d{2,3})\b",
    ],
    "monthly_payment_pi": [
        r"(?:Monthly )?Principal\s*&?\s*(?:and)?\s*Interest\s*:?\s*\$?\s*([\d,]+\.\d{2})",
        r"monthly (?:payments?|installments?) of\s*\$?\s*([\d,]+\.\d{2})",
        r"P\s*&\s*I\s*:?\s*\$?\s*([\d,]+\.\d{2})",
    ],
    "maturity_date": [
        r"Maturity Date\s*:?\s*" + _DATE_TAIL,
        r"(?:matures?|final payment[^\n]{0,40}due)(?:\s+on)?\s*:?\s*" + _DATE_TAIL,
        r"if not sooner paid,?\s*(?:due and payable|payable in full)(?:\s+on)?\s*" + _DATE_TAIL,
    ],
    "first_payment_date": [
        r"first (?:such )?payment[^\n]{0,40}(?:due|beginning|commencing)(?:\s+on)?\s*:?\s*" + _DATE_TAIL,
        r"(?:beginning|commencing)(?:\s+on)?\s+" + _DATE_TAIL,
    ],
    "closing_date": [
        r"Closing Date\s*:?\s*" + _DATE_TAIL,
        r"Date of Closing\s*:?\s*" + _DATE_TAIL,
        r"Settlement Date\s*:?\s*" + _DATE_TAIL,
    ],
    "cd_issue_date": [
        r"Date Issued\s*:?\s*" + _DATE_TAIL,
    ],
    "execution_date": [
        r"(?:executed|dated|signed)(?:\s+effective)?(?:\s+as of)?(?:\s+on)?(?:\s+this)?\s*:?\s*" + _DATE_TAIL,
        r"Date\s*:?\s*" + _DATE_TAIL,
    ],
    "occupancy": [
        r"(primary residence|principal residence|owner[- ]occupied|investment property|non[- ]owner[- ]occupied|second(?:ary)? home|business purpose)",
        r"Occupancy\s*:?\s*([A-Za-z][^\n]{2,50})",
    ],
    "homestead_designation": [
        r"([^\n]{0,80}homestead[^\n]{0,120})",
    ],
    "notarization_present": [
        r"(acknowledged before me[^\n]{0,120}|Notary Public[^\n]{0,80})",
    ],
    "escrow_required": [
        r"(will have an escrow account|will not have an escrow account|Escrow\s*:?\s*(?:Yes|No))",
    ],
    "escrow_other_items": [
        r"escrow[^\n]{0,200}?\bOther\s*:?\s*([A-Za-z][^\n]{2,80})",
        r"Initial Escrow Payment[^\n]{0,120}\n(?:[^\n]*\n){0,8}?\s*Other\s*:?\s*([A-Za-z][^\n]{2,80})",
    ],
    "qm_status": [
        r"(?:QM|Qualified Mortgage)\s*(?:Status|Determination|Result)?\s*:?\s*([A-Za-z][^\n]{2,80})",
        r"(is a Qualified Mortgage[^\n]{0,80}|is not a Qualified Mortgage[^\n]{0,80})",
    ],
    "points_and_fees_pct": [
        r"Points (?:and|&) Fees[^%\n]{0,80}?([\d.]+)\s*%",
    ],
    "points_and_fees_amount": [
        r"Points (?:and|&) Fees\s*(?:Total)?\s*:?\s*\$\s*([\d,]+(?:\.\d{2})?)",
        r"Total Points (?:and|&) Fees\s*:?\s*\$\s*([\d,]+(?:\.\d{2})?)",
    ],
    "points_and_fees_limit_pct": [
        r"(?:limit|threshold|cap)[^%\n]{0,60}?([\d.]+)\s*%",
    ],
    "county": [
        r"County of\s+([A-Z][A-Za-z]+)",
        r"([A-Z][A-Za-z]+)\s+County,?\s*Texas",
    ],
    "legal_description": [],  # handled specially below
}

_LEGAL_LEADINS = [
    r"legal description\s*:?",
    r"(?:real property|land|property)\s+(?:legally\s+)?described as(?:\s+follows)?\s*:?",
    r"the following described (?:real )?property[^:\n]*:?",
    r"BEING\b",
]


def _extract_legal_description(pages: list[dict]) -> tuple[int, str, str] | None:
    for p in pages:
        text = p["text"]
        for leadin in _LEGAL_LEADINS:
            m = re.search(leadin, text, re.I)
            if m:
                chunk = text[m.end(): m.end() + 700]
                chunk = re.split(r"\n\s*\n", chunk)[0]
                chunk = _clean(chunk)
                if len(chunk) >= 25 and re.search(r"lot|acre|block|abstract|survey|tract", chunk, re.I):
                    return p["page"], chunk, chunk[:300]
        # fallback: a sentence containing Lot + Block/Addition/Subdivision
        m = re.search(r"(Lot[^\n.;]{5,300}(?:Addition|Subdivision|County|Texas)[^\n.;]{0,120})", text, re.I)
        if m:
            return p["page"], _clean(m.group(1)), _clean(m.group(0))[:300]
    return None


def extract_fields(doc_id: str, doc_type: str, pages_doc: dict) -> list[dict]:
    pages = pages_doc.get("pages", [])
    wanted = list(REQUIRED_FIELDS.get(doc_type, [])) + list(OPTIONAL_FIELDS.get(doc_type, []))
    out: list[dict] = []
    for field in wanted:
        if field == "legal_description":
            hit = _extract_legal_description(pages)
            if hit:
                page, value, quote = hit
                out.append(_entry(doc_id, field, value, page, quote))
            continue
        for pattern in _EXTRACTORS.get(field, []):
            hit = _search(pages, pattern)
            if hit:
                page, m, quote = hit
                value = _clean(m.group(1) if m.groups() else m.group(0))
                out.append(_entry(doc_id, field, value, page, quote))
                break
    return out


def _entry(doc_id: str, field: str, value: str, page: int, quote: str) -> dict:
    return {
        "id": f"{doc_id}.{field}",
        "field": field,
        "doc_id": doc_id,
        "label": schema.FIELD_CATALOG[field]["label"],
        "value": value,
        "source": {"doc_id": doc_id, "page": page, "quote": quote},
        "status": "extracted",
        "confidence": "medium",
        "extracted_by": "regex",
    }


# ---------------------------------------------------------------------------
# package assembly from a run directory of *.pages.json files
# ---------------------------------------------------------------------------

def ingest_run_dir(run_dir: str | Path, pkg: dict) -> dict:
    """Classify every text/<name>.pages.json and prefill fields into pkg.

    Never overwrites fields a human has confirmed/corrected; re-running is safe.
    """
    run_dir = Path(run_dir)
    text_dir = run_dir / "text"
    if not text_dir.is_dir():
        raise SystemExit(f"No text/ directory in {run_dir} — run pdftext first (see README).")

    protected = {(e["doc_id"], e["field"]) for e in pkg.get("fields", [])
                 if e.get("status") in ("confirmed", "corrected")}
    existing_docs = {d.get("file_name"): d for d in pkg.get("documents", [])}
    used_ids = {d["id"] for d in pkg.get("documents", [])}

    for path in sorted(text_dir.glob("*.pages.json")):
        with open(path, "r", encoding="utf-8") as f:
            pages_doc = json.load(f)
        fname = pages_doc.get("file", path.stem)
        doc = existing_docs.get(fname)
        doc_type, confidence, evidence = classify(pages_doc)
        if doc is None:
            base = re.sub(r"[^a-z0-9]+", "_", doc_type)
            doc_id = base
            n = 2
            while doc_id in used_ids:
                doc_id = f"{base}_{n}"
                n += 1
            used_ids.add(doc_id)
            doc = {
                "id": doc_id,
                "type": doc_type,
                "file_name": fname,
                "drive_file_id": pages_doc.get("drive_file_id", ""),
                "pages": pages_doc.get("num_pages"),
                "readable": pages_doc.get("readable", True),
                "classification": {"by": "regex", "confidence": confidence, "evidence": evidence},
                "notes": "",
            }
            pkg.setdefault("documents", []).append(doc)
        else:
            doc["pages"] = pages_doc.get("num_pages")
            doc["readable"] = pages_doc.get("readable", True)

        if not doc.get("readable", True):
            continue  # never extract from an unreadable doc

        new_fields = extract_fields(doc["id"], doc["type"], pages_doc)
        old = {(e["doc_id"], e["field"]): i for i, e in enumerate(pkg.get("fields", []))}
        for nf in new_fields:
            key = (nf["doc_id"], nf["field"])
            if key in protected:
                continue
            if key in old:
                pkg["fields"][old[key]] = nf
            else:
                pkg.setdefault("fields", []).append(nf)
    return pkg
