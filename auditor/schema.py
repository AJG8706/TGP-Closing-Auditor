"""Package schema: document types, field catalog, load/save helpers.

A "package" is one closing folder = one audit run, stored as package.json in a
run directory (runs/<deal-name>/). Every extracted field carries its source
document and page so findings always trace back to a citation.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Document types (skill workflow step 1 — Document Discovery)
# ---------------------------------------------------------------------------

DOC_TYPES = {
    "buyer_cd": {"label": "Buyer Closing Disclosure", "expected": True},
    "seller_cd": {"label": "Seller Closing Disclosure", "expected": True},
    "promissory_note": {"label": "Promissory Note", "expected": True},
    "deed_of_trust": {"label": "Deed of Trust", "expected": True},
    "warranty_deed": {"label": "Warranty Deed", "expected": True},
    "loan_application": {"label": "Loan Application (1003/URLA)", "expected": True},
    "qm_report": {"label": "QM Report", "expected": True},
    "servicing_agreement": {"label": "Servicing Agreement", "expected": True},
    "homestead_affidavit": {"label": "Homestead/Occupancy Affidavit", "expected": False},
    "title_commitment": {"label": "Title Commitment", "expected": False},
    "insurance": {"label": "Insurance", "expected": False},
    "other": {"label": "Other / Unclassified", "expected": False},
}

# Core instruments whose absence is called out prominently.
CORE_DOC_TYPES = ["buyer_cd", "promissory_note", "deed_of_trust", "warranty_deed"]

# ---------------------------------------------------------------------------
# Field catalog (skill workflow step 2 — Data Extraction)
# kind: money | text | date | percent | int | bool | list
# ---------------------------------------------------------------------------

FIELD_CATALOG = {
    "property_address": {"label": "Property street address", "kind": "text"},
    "legal_description": {"label": "Complete legal description", "kind": "text"},
    "county": {"label": "County / State", "kind": "text"},
    "borrower_names": {"label": "Borrower/buyer name(s), exact spelling", "kind": "text"},
    "seller_name": {"label": "Seller/grantor entity name", "kind": "text"},
    "lender_name": {"label": "Lender/mortgagee name", "kind": "text"},
    "servicer_name": {"label": "Servicer", "kind": "text"},
    "sale_price": {"label": "Sale price", "kind": "money"},
    "loan_amount": {"label": "Loan amount (numerals)", "kind": "money"},
    "principal_words": {"label": "Principal amount in words (Note)", "kind": "text"},
    "down_payment": {"label": "Down payment", "kind": "money"},
    "interest_rate": {"label": "Interest rate", "kind": "percent"},
    "rate_type": {"label": "Rate type (fixed/adjustable)", "kind": "text"},
    "term_months": {"label": "Term (months)", "kind": "int"},
    "monthly_payment_pi": {"label": "Monthly payment (P&I)", "kind": "money"},
    "maturity_date": {"label": "Maturity date", "kind": "date"},
    "first_payment_date": {"label": "First payment date", "kind": "date"},
    "closing_date": {"label": "Closing/consummation date", "kind": "date"},
    "execution_date": {"label": "Execution date", "kind": "date"},
    "cd_issue_date": {"label": "CD issue date", "kind": "date"},
    "cd_received_date": {"label": "CD received/delivered date", "kind": "date"},
    "occupancy": {"label": "Occupancy designation", "kind": "text"},
    "homestead_designation": {"label": "Homestead designation", "kind": "text"},
    "qm_status": {"label": "QM status", "kind": "text"},
    "points_and_fees_pct": {"label": "Points & fees (%)", "kind": "percent"},
    "points_and_fees_amount": {"label": "Points & fees ($)", "kind": "money"},
    "points_and_fees_limit_pct": {"label": "Points & fees limit (%) per QM report", "kind": "percent"},
    "escrow_required": {"label": "Escrow account (yes/no)", "kind": "text"},
    "escrow_other_items": {"label": 'Escrow "Other" items', "kind": "text"},
    "notarization_present": {"label": "Notarization present (yes/no)", "kind": "text"},
}

# Fields the audit expects per document type (drives the D-3 data-gap check).
REQUIRED_FIELDS = {
    "buyer_cd": [
        "property_address", "borrower_names", "lender_name", "sale_price",
        "loan_amount", "down_payment", "interest_rate", "term_months",
        "monthly_payment_pi", "closing_date", "cd_issue_date",
        "escrow_required", "escrow_other_items",
    ],
    "seller_cd": ["property_address", "borrower_names", "seller_name", "sale_price", "closing_date"],
    "promissory_note": [
        "property_address", "borrower_names", "lender_name", "loan_amount",
        "principal_words", "interest_rate", "term_months", "monthly_payment_pi",
        "maturity_date", "execution_date",
    ],
    "deed_of_trust": [
        "property_address", "legal_description", "borrower_names", "lender_name",
        "execution_date", "occupancy", "homestead_designation", "notarization_present",
    ],
    "warranty_deed": [
        "property_address", "legal_description", "borrower_names", "seller_name",
        "execution_date", "notarization_present",
    ],
    "loan_application": ["property_address", "borrower_names", "loan_amount", "occupancy"],
    "qm_report": [
        "borrower_names", "sale_price", "loan_amount", "qm_status",
        "points_and_fees_pct", "occupancy",
    ],
    "servicing_agreement": ["borrower_names", "lender_name", "servicer_name"],
}

# Optional fields worth extracting when present (not gap-flagged if absent).
OPTIONAL_FIELDS = {
    "buyer_cd": ["cd_received_date", "rate_type", "county"],
    "promissory_note": ["first_payment_date", "rate_type"],
    "deed_of_trust": ["county"],
    "warranty_deed": ["county"],
    "qm_report": ["points_and_fees_amount", "points_and_fees_limit_pct", "monthly_payment_pi", "property_address"],
    "homestead_affidavit": ["occupancy", "homestead_designation", "borrower_names"],
    "title_commitment": ["legal_description", "property_address"],
}

FIELD_STATUSES = ("extracted", "confirmed", "corrected", "not_found")


# ---------------------------------------------------------------------------
# Package load/save
# ---------------------------------------------------------------------------

def new_package(name: str, drive_folder_url: str = "", drive_folder_id: str = "") -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "deal": {
            "name": name,
            "drive_folder_url": drive_folder_url,
            "drive_folder_id": drive_folder_id,
            "created": date.today().isoformat(),
            "notes": "",
        },
        "documents": [],
        "fields": [],
        "monday": {"enabled": False, "board_id": "", "group_id": ""},
    }


def load_package(path: str | Path) -> dict:
    path = Path(path)
    if path.is_dir():
        path = path / "package.json"
    with open(path, "r", encoding="utf-8") as f:
        pkg = json.load(f)
    if pkg.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported package schema_version: {pkg.get('schema_version')}")
    return pkg


def save_package(pkg: dict, path: str | Path) -> None:
    path = Path(path)
    if path.is_dir():
        path = path / "package.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pkg, f, indent=2, ensure_ascii=False)
        f.write("\n")


def doc_by_id(pkg: dict, doc_id: str) -> dict | None:
    for d in pkg.get("documents", []):
        if d.get("id") == doc_id:
            return d
    return None


def doc_label(pkg: dict, doc_id: str) -> str:
    d = doc_by_id(pkg, doc_id)
    if not d:
        return doc_id
    type_label = DOC_TYPES.get(d.get("type", "other"), DOC_TYPES["other"])["label"]
    return type_label


def docs_of_type(pkg: dict, doc_type: str) -> list[dict]:
    return [d for d in pkg.get("documents", []) if d.get("type") == doc_type]


def field_entries(pkg: dict, field: str, doc_id: str | None = None) -> list[dict]:
    out = []
    for e in pkg.get("fields", []):
        if e.get("field") != field:
            continue
        if doc_id is not None and e.get("doc_id") != doc_id:
            continue
        out.append(e)
    return out


def usable(entry: dict) -> bool:
    """A field entry counts for the audit if it has a value and wasn't marked not-found."""
    return bool(str(entry.get("value", "")).strip()) and entry.get("status") != "not_found"


def missing_expected_types(pkg: dict) -> list[str]:
    present = {d.get("type") for d in pkg.get("documents", [])}
    return [t for t, meta in DOC_TYPES.items() if meta["expected"] and t not in present]


# ---------------------------------------------------------------------------
# Value parsing (engine-side; never mutates the stored string)
# ---------------------------------------------------------------------------

_MONEY_RE = re.compile(r"-?\$?\s*([\d,]+(?:\.\d{1,2})?)")


def parse_money(value: str) -> Decimal | None:
    if value is None:
        return None
    m = _MONEY_RE.search(str(value))
    if not m:
        return None
    try:
        return Decimal(m.group(1).replace(",", ""))
    except InvalidOperation:
        return None


def parse_percent(value: str) -> Decimal | None:
    if value is None:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*%?", str(value))
    if not m:
        return None
    try:
        return Decimal(m.group(1))
    except InvalidOperation:
        return None


def parse_int(value: str) -> int | None:
    m = re.search(r"\d+", str(value or ""))
    return int(m.group(0)) if m else None


_MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], start=1)}
_MONTHS.update({m[:3].lower(): i for m, i in ((k.capitalize(), v) for k, v in _MONTHS.items())})


def parse_date(value: str) -> date | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    # "the 5th day of January, 2026" (common in notes and deeds)
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+day\s+of\s+([A-Za-z]+),?\s+(\d{4})", s, re.I)
    if m:
        month = _MONTHS.get(m.group(2).lower()[:3])
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(1)))
            except ValueError:
                return None
    # "January 5, 2026" embedded in longer text
    m = re.search(r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
    if m:
        month = _MONTHS.get(m.group(1).lower()[:3])
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(2)))
            except ValueError:
                return None
    return None


def parse_value(kind: str, value: str):
    if kind == "money":
        return parse_money(value)
    if kind == "percent":
        return parse_percent(value)
    if kind == "int":
        return parse_int(value)
    if kind == "date":
        return parse_date(value)
    return str(value).strip() if value is not None else None


def fmt_money(d: Decimal) -> str:
    return f"${d:,.2f}"
