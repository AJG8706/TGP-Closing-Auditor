"""Audit engine — applies rules/ruleset.md to a package and produces findings.

Design rules honored throughout:
  * Every finding cites rule ID + source document and page for each value.
  * Missing/unreadable/unparseable data raises a flag; it never silently
    passes and the engine never fabricates a value.
  * Calculation work (business days, maturity, words-vs-numerals) is emitted
    as human-checkable text.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from . import busdays, names, numwords, rules, schema
from .schema import (DOC_TYPES, FIELD_CATALOG, REQUIRED_FIELDS, doc_by_id,
                     field_entries, fmt_money, parse_date, parse_int,
                     parse_money, parse_percent, usable)

DISCLAIMER = (
    "This report is a factual continuity check of the documents listed, "
    "produced with software assistance. It is not legal advice. Verify every "
    "finding against the source documents before acting on it."
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _detail(pkg: dict, entry: dict, label: str | None = None) -> dict:
    d = doc_by_id(pkg, entry.get("doc_id", "")) or {}
    src = entry.get("source", {}) or {}
    return {
        "label": label or "",
        "value": str(entry.get("value", "")).strip(),
        "doc": schema.doc_label(pkg, entry.get("doc_id", "")),
        "file": d.get("file_name", ""),
        "page": src.get("page"),
        "quote": src.get("quote", ""),
        "status": entry.get("status", "extracted"),
    }


def _finding(rule_id: str, severity: str, issue: str, details: list[dict],
             impact: str, action: str, math: str | None = None) -> dict:
    meta = rules.RULES[rule_id]
    return {
        "rule_id": rule_id,
        "rule_title": meta["title"],
        "severity": severity,
        "category": meta["category"],
        "issue": issue,
        "details": details,
        "impact": impact,
        "action": action,
        "math": math,
    }


def _verified(rule_id: str, note: str, math: str | None = None) -> dict:
    meta = rules.RULES[rule_id]
    return {"rule_id": rule_id, "rule_title": meta["title"], "note": note, "math": math}


def _usable_entries(pkg: dict, field: str, doc_types: list[str] | None = None) -> list[dict]:
    out = []
    for e in field_entries(pkg, field):
        if not usable(e):
            continue
        d = doc_by_id(pkg, e.get("doc_id", ""))
        if d is None or not d.get("readable", True):
            continue
        if doc_types is not None and d.get("type") not in doc_types:
            continue
        out.append(e)
    return out


def _first_entry(pkg: dict, field: str, preferred_types: list[str]) -> dict | None:
    ents = _usable_entries(pkg, field)
    for t in preferred_types:
        for e in ents:
            d = doc_by_id(pkg, e["doc_id"])
            if d and d.get("type") == t:
                return e
    return ents[0] if ents else None


def _money_spread(entries: list[dict]) -> tuple[Decimal | None, list[tuple[dict, Decimal]]]:
    parsed = []
    for e in entries:
        v = parse_money(e.get("value"))
        if v is not None:
            parsed.append((e, v))
    if len(parsed) < 2:
        return None, parsed
    vals = [v for _, v in parsed]
    return max(vals) - min(vals), parsed


# ---------------------------------------------------------------------------
# normalizers for addresses / legal descriptions / occupancy
# ---------------------------------------------------------------------------

_ADDR_ABBREV = {
    "st": "street", "rd": "road", "dr": "drive", "ln": "lane", "ave": "avenue",
    "av": "avenue", "hwy": "highway", "ct": "court", "blvd": "boulevard",
    "pkwy": "parkway", "cir": "circle", "trl": "trail", "pl": "place",
    "cr": "county road", "n": "north", "s": "south", "e": "east", "w": "west",
    "tx": "texas",
}


def _norm_address(s: str) -> str:
    t = re.sub(r"[.,#]+", " ", str(s or "").lower())
    tokens = [(_ADDR_ABBREV.get(tok, tok)) for tok in t.split()]
    return " ".join(tokens)


def _street_part(s: str) -> str:
    raw = str(s or "").split(",")[0]
    return _norm_address(raw)


def _norm_text(s: str) -> str:
    t = re.sub(r"[^\w\s/]", " ", str(s or "").lower())
    return re.sub(r"\s+", " ", t).strip()


_LEGAL_TOKENS = {
    "lot": r"\blot\s*(?:no\.?|number)?\s*([\w.\-]+)",
    "block": r"\bblock\s*(?:no\.?|number)?\s*([\w.\-]+)",
    "abstract": r"\babstract\s*(?:no\.?|number)?\s*([\w.\-]+)",
    "section": r"\bsection\s*(?:no\.?|number)?\s*([\w.\-]+)",
    "acres": r"([\d.]+)\s*acres?",
    "volume": r"\bvolume\s*([\w.\-]+)",
    "page": r"\bpage\s*([\w.\-]+)",
    "cabinet": r"\bcabinet\s*([\w.\-]+)",
    "slide": r"\bslide\s*([\w.\-]+)",
    "instrument": r"\binstrument\s*(?:no\.?|number)?\s*#?\s*([\w.\-]+)",
    "document": r"\bdocument\s*(?:no\.?|number)?\s*#?\s*([\w.\-]+)",
}
_RECORDING_KEYS = {"volume", "page", "cabinet", "slide", "instrument", "document"}


def _legal_tokens(s: str) -> dict[str, str]:
    t = _norm_text(s)
    out = {}
    for key, pattern in _LEGAL_TOKENS.items():
        m = re.search(pattern, t)
        if m:
            out[key] = m.group(1).strip(".").strip("-")
    return out


def norm_occupancy(s: str) -> str:
    t = str(s or "").lower()
    if not t.strip():
        return "unknown"
    if any(k in t for k in ("invest", "non-owner", "nonowner", "business", "rental")):
        return "investment"
    if "second" in t or "vacation" in t:
        return "secondary"
    if any(k in t for k in ("primary", "principal residence", "owner occup", "owner-occup", "homestead")):
        return "primary"
    return "unknown"


_NEGATIVE = {"no", "none", "n/a", "na", "absent", "missing", "not present", "false", "not found"}


def _is_negative(value: str) -> bool:
    return str(value or "").strip().lower() in _NEGATIVE


# ---------------------------------------------------------------------------
# the audit
# ---------------------------------------------------------------------------

def run_audit(pkg: dict) -> dict:
    findings: list[dict] = []
    verified: list[dict] = []
    review_flags: list[dict] = []   # D-1 unreadable docs
    gaps: list[dict] = []           # D-3 data gaps

    # ---- D-1: unreadable documents ------------------------------------
    for d in pkg.get("documents", []):
        if not d.get("readable", True):
            review_flags.append({
                "rule_id": "D-1",
                "file": d.get("file_name", "(unnamed file)"),
                "type": DOC_TYPES.get(d.get("type", "other"), DOC_TYPES["other"])["label"],
                "note": d.get("notes") or
                        "No extractable text (likely a scanned image). Not analyzed — "
                        "review this document manually; nothing in this report covers it.",
            })

    # ---- D-2: missing expected documents -------------------------------
    missing_types = schema.missing_expected_types(pkg)
    missing_docs = [DOC_TYPES[t]["label"] for t in missing_types]
    core_missing = [DOC_TYPES[t]["label"] for t in missing_types if t in schema.CORE_DOC_TYPES]

    # ---- reference closing date ----------------------------------------
    closing_entry = _first_entry(pkg, "closing_date", ["buyer_cd", "seller_cd", "warranty_deed"])
    closing_dt = parse_date(closing_entry["value"]) if closing_entry else None

    # =====================================================================
    # PRIORITY 1 — Property descriptions
    # =====================================================================

    # P1-1 legal description DOT vs WD
    dot_legal = _first_entry(pkg, "legal_description", ["deed_of_trust"])
    wd_legal = _first_entry(pkg, "legal_description", ["warranty_deed"])
    dot_legal = dot_legal if dot_legal and doc_by_id(pkg, dot_legal["doc_id"]).get("type") == "deed_of_trust" else None
    wd_legal = wd_legal if wd_legal and doc_by_id(pkg, wd_legal["doc_id"]).get("type") == "warranty_deed" else None
    if dot_legal and wd_legal:
        a, b = dot_legal["value"].strip(), wd_legal["value"].strip()
        det = [_detail(pkg, dot_legal, "Deed of Trust legal description"),
               _detail(pkg, wd_legal, "Warranty Deed legal description")]
        if a == b:
            verified.append(_verified("P1-1", "Legal descriptions match exactly (character-for-character)."))
        elif _norm_text(a) == _norm_text(b):
            findings.append(_finding(
                "P1-1", "MEDIUM",
                "Legal description formatting differences between Deed of Trust and Warranty Deed",
                det,
                "Substance matches after normalizing case/punctuation/whitespace, but the texts are "
                "not character-identical. Formatting-only differences are low risk but worth conforming.",
                "Compare the two texts side by side and conform formatting at the next document touch.",
            ))
        else:
            ta, tb = _legal_tokens(a), _legal_tokens(b)
            conflicts = [k for k in ("lot", "block", "section", "abstract", "acres")
                         if k in ta and k in tb and ta[k] != tb[k]]
            similarity = SequenceMatcher(None, _norm_text(a), _norm_text(b)).ratio()
            if conflicts or similarity < 0.6:
                what = (" / ".join(f"{k}: DOT '{ta.get(k)}' vs WD '{tb.get(k)}'" for k in conflicts)
                        if conflicts else "texts describe substantially different property")
                findings.append(_finding(
                    "P1-1", "CRITICAL",
                    f"Legal description discrepancy between Deed of Trust and Warranty Deed ({what})",
                    det,
                    "Deed conveys different property than the DOT secures. Lien may not be properly "
                    "perfected against the intended property.",
                    "URGENT — Verify the correct legal description with the title company. Correct and "
                    "re-record the erroneous document before closing/funding.",
                ))
            else:
                rec_a = _RECORDING_KEYS & set(ta)
                rec_b = _RECORDING_KEYS & set(tb)
                if (rec_a and not rec_b) or (rec_b and not rec_a):
                    lacking = "Warranty Deed" if (rec_a and not rec_b) else "Deed of Trust"
                    issue = f"Recording reference present in one instrument but missing from the {lacking}"
                else:
                    issue = ("Legal descriptions differ beyond formatting; one may be missing or "
                             "restating elements (lot/block tokens agree)")
                findings.append(_finding(
                    "P1-1", "HIGH", issue, det,
                    "Missing or incomplete legal description elements can impair recording quality "
                    "and later title work.",
                    "Compare both descriptions against the title commitment; complete the missing "
                    "elements before recording.",
                ))
    else:
        for label, ent, dtype in (("Deed of Trust", dot_legal, "deed_of_trust"),
                                  ("Warranty Deed", wd_legal, "warranty_deed")):
            if ent is None and schema.docs_of_type(pkg, dtype):
                gaps.append({"rule_id": "D-3", "doc": label,
                             "field": "Complete legal description",
                             "note": "Not extracted/confirmed — P1-1 legal-description match could not be run."})

    # P1-2 street address across all documents
    addr_entries = _usable_entries(pkg, "property_address")
    if len(addr_entries) >= 2:
        ref = addr_entries[0]
        street_groups = {}
        for e in addr_entries:
            street_groups.setdefault(_street_part(e["value"]), []).append(e)
        full_norms = {_norm_address(e["value"]) for e in addr_entries}
        raws = {e["value"].strip() for e in addr_entries}
        det = [_detail(pkg, e) for e in addr_entries]
        if len(street_groups) > 1:
            findings.append(_finding(
                "P1-2", "CRITICAL",
                "Street address differs substantively across documents (different street number/name)",
                det,
                "Documents may reference the wrong property.",
                "URGENT — Verify the correct address against the legal description and title "
                "commitment; correct the erroneous document(s).",
            ))
        elif len(full_norms) > 1:
            findings.append(_finding(
                "P1-2", "MEDIUM",
                "Address city/ZIP or secondary elements inconsistent across documents "
                "(street number and name agree)",
                det,
                "City/ZIP inconsistencies can cause mail, tax, and recording friction.",
                "Confirm the correct full address and conform the outliers.",
            ))
        elif len(raws) > 1:
            findings.append(_finding(
                "P1-2", "LOW",
                "Address abbreviation/capitalization differences only",
                det,
                "Informational — same address, different formatting.",
                "No action required; conform at next document touch if desired.",
            ))
        else:
            verified.append(_verified("P1-2", f"Street address consistent across {len(addr_entries)} documents."))
        _ = ref

    # =====================================================================
    # PRIORITY 2 — Dollar amounts
    # =====================================================================

    # P2-1 words vs numerals on the Note
    words_entry = _first_entry(pkg, "principal_words", ["promissory_note"])
    note_amount_entry = None
    for e in _usable_entries(pkg, "loan_amount", ["promissory_note"]):
        note_amount_entry = e
        break
    if words_entry and note_amount_entry:
        words_val = numwords.words_to_number(words_entry["value"])
        num_val = parse_money(note_amount_entry["value"])
        det = [_detail(pkg, words_entry, "Principal in words (Note)"),
               _detail(pkg, note_amount_entry, "Principal in numerals (Note)")]
        if words_val is None or num_val is None:
            which = "amount in words" if words_val is None else "numeric principal"
            gaps.append({"rule_id": "D-3", "doc": "Promissory Note",
                         "field": FIELD_CATALOG["principal_words"]["label"],
                         "note": f"The {which} could not be parsed — words-vs-numerals check (P2-1) "
                                 "needs manual verification. The tool does not guess."})
        else:
            math = (f"Words parse to: {fmt_money(words_val)}\n"
                    f"Numerals read:  {fmt_money(num_val)}\n"
                    f"Difference:     {fmt_money(abs(words_val - num_val))}")
            if words_val == num_val:
                verified.append(_verified("P2-1", "Principal in words equals principal in numerals.", math))
            else:
                findings.append(_finding(
                    "P2-1", "CRITICAL",
                    "Principal in words does not match principal in numerals on the Note",
                    det,
                    "Words and numerals conflict on the operative debt instrument; under commercial-law "
                    "convention the words typically control, which changes the debt amount.",
                    "Determine the intended principal; correct and re-execute the Note before closing.",
                    math,
                ))
    elif schema.docs_of_type(pkg, "promissory_note"):
        gaps.append({"rule_id": "D-3", "doc": "Promissory Note",
                     "field": "Principal in words / numerals",
                     "note": "Missing one or both values — words-vs-numerals check (P2-1) could not run."})

    # P2-2 loan amount across documents
    loan_entries = _usable_entries(pkg, "loan_amount")
    spread, parsed = _money_spread(loan_entries)
    if spread is not None:
        det = [_detail(pkg, e) for e, _ in parsed]
        math = "\n".join(f"{d['doc']} (p.{d['page']}): {fmt_money(v)}" for d, v in
                         ((_detail(pkg, e), v) for e, v in parsed))
        math += f"\nSpread (max - min): {fmt_money(spread)}  |  CRITICAL threshold: > {fmt_money(rules.THRESHOLD_PRINCIPAL)}"
        if spread == 0:
            verified.append(_verified("P2-2", f"Loan amount consistent across {len(parsed)} documents.", math))
        elif spread > rules.THRESHOLD_PRINCIPAL:
            findings.append(_finding(
                "P2-2", "CRITICAL",
                f"Principal discrepancy of {fmt_money(spread)} across documents (threshold: >$100)",
                det,
                "The financed amount is inconsistent across the package; the security instrument or "
                "disclosures may not match the actual debt.",
                "Identify the correct principal from the executed Note; correct all conflicting documents.",
                math,
            ))
        else:
            sev = "LOW" if spread < rules.ROUNDING_LOW else "MEDIUM"
            findings.append(_finding(
                "P2-2", sev,
                f"Loan amount varies by {fmt_money(spread)} across documents "
                f"(at/below the $100 CRITICAL threshold)",
                det,
                "Sub-threshold variance — likely rounding or a stale figure." if sev == "MEDIUM"
                else "Rounding under $1 — informational.",
                "Reconcile if time permits; confirm the Note figure is the operative one.",
                math,
            ))

    # P2-3 sale price across Buyer CD, Seller CD, QM Report
    sp_entries = _usable_entries(pkg, "sale_price", ["buyer_cd", "seller_cd", "qm_report"])
    spread, parsed = _money_spread(sp_entries)
    if spread is not None:
        det = [_detail(pkg, e) for e, _ in parsed]
        math = "\n".join(f"{_detail(pkg, e)['doc']} (p.{_detail(pkg, e)['page']}): {fmt_money(v)}"
                         for e, v in parsed)
        math += f"\nSpread (max - min): {fmt_money(spread)}  |  CRITICAL threshold: > {fmt_money(rules.THRESHOLD_SALE_PRICE)}"
        if spread == 0:
            verified.append(_verified("P2-3", f"Sale price consistent across {len(parsed)} documents.", math))
        elif spread > rules.THRESHOLD_SALE_PRICE:
            findings.append(_finding(
                "P2-3", "CRITICAL",
                f"Sale price mismatch of {fmt_money(spread)} across Buyer CD / Seller CD / QM Report "
                f"(threshold: >$500)",
                det,
                "Buyer and seller disclosures (or the QM analysis) do not describe the same transaction "
                "price; downstream figures (LTV, cash to close, QM test) may be computed off the wrong price.",
                "Determine the contract price; correct the conflicting disclosure(s) and re-issue.",
                math,
            ))
        else:
            sev = "LOW" if spread < rules.ROUNDING_LOW else "MEDIUM"
            findings.append(_finding(
                "P2-3", sev,
                f"Sale price varies by {fmt_money(spread)} across documents "
                f"(at/below the $500 CRITICAL threshold)",
                det,
                "Sub-threshold variance." if sev == "MEDIUM" else "Rounding under $1 — informational.",
                "Reconcile if time permits.",
                math,
            ))
    elif len(sp_entries) == 1:
        gaps.append({"rule_id": "D-3", "doc": "Package",
                     "field": "Sale price",
                     "note": "Only one sale-price value available — cross-document check (P2-3) could not run."})

    # P2-4 monthly payment
    mp_entries = _usable_entries(pkg, "monthly_payment_pi")
    spread, parsed = _money_spread(mp_entries)
    if spread is not None:
        det = [_detail(pkg, e) for e, _ in parsed]
        math = "\n".join(f"{_detail(pkg, e)['doc']} (p.{_detail(pkg, e)['page']}): {fmt_money(v)}"
                         for e, v in parsed)
        math += f"\nSpread (max - min): {fmt_money(spread)}  |  HIGH threshold: > {fmt_money(rules.THRESHOLD_PAYMENT)}/month"
        if spread == 0:
            verified.append(_verified("P2-4", f"Monthly P&I consistent across {len(parsed)} documents.", math))
        elif spread > rules.THRESHOLD_PAYMENT:
            findings.append(_finding(
                "P2-4", "HIGH",
                f"Monthly payment differs by {fmt_money(spread)}/month across documents (threshold: >$10)",
                det,
                "The borrower's disclosed payment does not match the Note; servicing will collect a "
                "different amount than disclosed.",
                "Recompute P&I from the Note terms; correct the conflicting document(s).",
                math,
            ))
        else:
            sev = "LOW" if spread < rules.ROUNDING_LOW else "MEDIUM"
            findings.append(_finding(
                "P2-4", sev,
                f"Monthly payment varies by {fmt_money(spread)}/month (at/below the $10 HIGH threshold)",
                det,
                "Sub-threshold variance." if sev == "MEDIUM" else "Rounding under $1 — informational.",
                "Reconcile if time permits.",
                math,
            ))

    # =====================================================================
    # PRIORITY 3 — Party names
    # =====================================================================

    def _name_check(rule_id: str, field: str, entity: bool, who: str,
                    doc_types: list[str] | None = None):
        entries = _usable_entries(pkg, field, doc_types)
        if len(entries) < 2:
            return
        values = [e["value"].strip() for e in entries]
        cls, pair = names.worst_classification(values, entity=entity)
        det = [_detail(pkg, e) for e in entries]
        if cls == "match":
            verified.append(_verified(rule_id, f"{who} consistent (exact) across {len(entries)} documents."))
        elif cls == "case_only":
            findings.append(_finding(
                rule_id, "LOW",
                f"{who}: capitalization/punctuation differences only",
                det, "Informational — same name, different formatting.",
                "No action required.",
            ))
        elif cls == "variation":
            findings.append(_finding(
                rule_id, "HIGH",
                f"{who} spelling inconsistency ({pair[0]!r} vs {pair[1]!r})",
                det,
                "May affect note negotiability, assignment, and recording indexes.",
                f"Verify the correct spelling against government ID / formation documents. "
                f"Obtain a corrective affidavit or re-execute the affected document.",
            ))
        else:
            findings.append(_finding(
                rule_id, "CRITICAL",
                f"{who}: values appear to be completely different "
                f"({pair[0]!r} vs {pair[1]!r})",
                det,
                "A different person or entity on one instrument breaks the chain of "
                "obligation/title for the transaction.",
                "URGENT — Determine the correct party; correct and re-execute the erroneous "
                "document(s) before closing.",
            ))

    _name_check("P3-1", "borrower_names", entity=False, who="Borrower name")
    _name_check("P3-2", "lender_name", entity=True, who="Lender entity name")
    _name_check("P3-2", "seller_name", entity=True, who="Seller/grantor entity name")

    # =====================================================================
    # PRIORITY 4 — Dates
    # =====================================================================

    exec_entries = _usable_entries(pkg, "execution_date")
    if closing_dt is None:
        if exec_entries or _usable_entries(pkg, "cd_issue_date"):
            gaps.append({"rule_id": "D-3", "doc": "Package",
                         "field": "Closing/consummation date",
                         "note": "No usable closing date — date checks P4-1/P4-2/P4-3/P4-4 could not run."})
    else:
        closing_src = _detail(pkg, closing_entry)
        # P4-1 / P4-2 instrument dates
        post_dated, off_date, on_date = [], [], []
        for e in exec_entries:
            dt = parse_date(e["value"])
            if dt is None:
                gaps.append({"rule_id": "D-3", "doc": _detail(pkg, e)["doc"],
                             "field": "Execution date",
                             "note": f"Could not interpret date value {e['value']!r} — verify manually."})
                continue
            (post_dated if dt > closing_dt else off_date if dt != closing_dt else on_date).append((e, dt))
        if post_dated:
            det = [_detail(pkg, closing_entry, "Closing date")] + \
                  [_detail(pkg, e, "Execution date") for e, _ in post_dated]
            findings.append(_finding(
                "P4-1", "CRITICAL",
                f"{len(post_dated)} instrument(s) dated AFTER the closing date "
                f"({closing_dt.isoformat()})",
                det,
                "An instrument executed after closing cannot have been part of the closing; "
                "enforceability and recording chronology are compromised.",
                "URGENT — Verify actual execution dates; correct and re-execute/re-record as needed.",
            ))
        if off_date:
            det = [_detail(pkg, closing_entry, "Closing date")] + \
                  [_detail(pkg, e, "Execution date") for e, _ in off_date]
            findings.append(_finding(
                "P4-2", "HIGH",
                f"{len(off_date)} instrument(s) dated before, not on, the closing date "
                f"({closing_dt.isoformat()})",
                det,
                "Instrument dates that don't match closing suggest re-dated or stale documents.",
                "Confirm the intended closing date; conform instrument dates or document the reason.",
            ))
        if on_date and not post_dated and not off_date:
            verified.append(_verified(
                "P4-1", f"All {len(on_date)} dated instrument(s) executed on the closing date "
                        f"({closing_dt.isoformat()}); none post-dated."))

        # P4-3 CD timing (business-day math always shown)
        recv = _first_entry(pkg, "cd_received_date", ["buyer_cd"])
        issue_e = _first_entry(pkg, "cd_issue_date", ["buyer_cd"])
        delivery_entry = recv or issue_e
        if delivery_entry:
            delivery_dt = parse_date(delivery_entry["value"])
            if delivery_dt is None:
                gaps.append({"rule_id": "D-3", "doc": "Buyer Closing Disclosure",
                             "field": "CD issue/received date",
                             "note": f"Could not interpret {delivery_entry['value']!r} — CD-timing check needs manual review."})
            else:
                label = ("CD received" if recv else
                         "CD issued (no received date extracted — issue date used; "
                         "confirm actual receipt)")
                count, log = busdays.business_days_between(delivery_dt, closing_dt)
                math = busdays.format_day_log(delivery_dt, closing_dt, count, log, label)
                det = [_detail(pkg, delivery_entry, label),
                       _detail(pkg, closing_entry, "Closing date")]
                if count < rules.CD_MIN_BUSINESS_DAYS:
                    findings.append(_finding(
                        "P4-3", "CRITICAL",
                        f"CD delivered only {count} business day(s) before closing "
                        f"(TILA requires 3+)",
                        det,
                        "The TILA/TRID waiting period appears not satisfied; closing timing is a "
                        "regulatory defect that generally cannot be cured after the fact.",
                        "Confirm the actual CD receipt date. If genuinely under 3 business days, "
                        "consult compliance counsel before funding/purchase.",
                        math,
                    ))
                elif rules.CD_MEDIUM_RANGE[0] <= count <= rules.CD_MEDIUM_RANGE[1]:
                    findings.append(_finding(
                        "P4-3", "MEDIUM",
                        f"CD timeline of {count} business days (ruleset flags 4-5 business days "
                        f"for reconciliation)",
                        det,
                        "Longer-than-minimum CD timeline — verify no re-disclosure event occurred "
                        "between CD delivery and closing.",
                        "Confirm no terms changed after CD delivery; if they did, verify a revised "
                        "CD was issued.",
                        math,
                    ))
                else:
                    verified.append(_verified(
                        "P4-3", f"CD delivered {count} business days before closing (3+ required).", math))
        elif schema.docs_of_type(pkg, "buyer_cd"):
            gaps.append({"rule_id": "D-3", "doc": "Buyer Closing Disclosure",
                         "field": "CD issue/received date",
                         "note": "Not extracted — CD-timing check (P4-3) could not run."})

        # P4-4 maturity verification
        mat = _first_entry(pkg, "maturity_date", ["promissory_note"])
        term_e = _first_entry(pkg, "term_months", ["promissory_note", "buyer_cd"])
        if mat and term_e:
            mat_dt = parse_date(mat["value"])
            term = parse_int(term_e["value"])
            first_pay = _first_entry(pkg, "first_payment_date", ["promissory_note"])
            fp_dt = parse_date(first_pay["value"]) if first_pay else None
            if mat_dt is None or term is None:
                gaps.append({"rule_id": "D-3", "doc": "Promissory Note",
                             "field": "Maturity date / term",
                             "note": "Could not interpret maturity date or term — P4-4 needs manual review."})
            else:
                if fp_dt:
                    expected = busdays.add_months(fp_dt, term - 1)
                    basis = (f"first payment {fp_dt.isoformat()} + ({term} - 1) months "
                             f"= expected maturity {expected.isoformat()}")
                else:
                    expected = busdays.add_months(closing_dt, term)
                    basis = (f"closing {closing_dt.isoformat()} + {term} months "
                             f"= expected maturity {expected.isoformat()} "
                             f"(no first-payment date extracted; ±1 month tolerance applies)")
                diff_days = abs((mat_dt - expected).days)
                math = (f"Term: {term} months\n{basis}\n"
                        f"Stated maturity: {mat_dt.isoformat()}\n"
                        f"Difference: {diff_days} day(s)  |  CRITICAL threshold: > 1 month")
                det = [_detail(pkg, mat, "Stated maturity"), _detail(pkg, term_e, "Term")]
                if diff_days > rules.MATURITY_TOLERANCE_DAYS:
                    findings.append(_finding(
                        "P4-4", "CRITICAL",
                        f"Maturity date off by ~{diff_days} days from the computed expectation "
                        f"(threshold: >1 month)",
                        det,
                        "A wrong maturity changes the amortization and the borrower's obligation.",
                        "Recompute maturity from the Note's first payment date and term; correct "
                        "and re-execute if wrong.",
                        math,
                    ))
                else:
                    verified.append(_verified(
                        "P4-4", "Maturity date consistent with term (within 1-month tolerance).", math))
        elif schema.docs_of_type(pkg, "promissory_note"):
            gaps.append({"rule_id": "D-3", "doc": "Promissory Note",
                         "field": "Maturity date / term",
                         "note": "Missing maturity or term — maturity verification (P4-4) could not run."})

    # =====================================================================
    # ADDITIONAL CHECKS
    # =====================================================================

    # A-1 occupancy cross-check (table always produced)
    occ_entries = _usable_entries(pkg, "occupancy")
    occupancy_table = []
    normalized_vals = set()
    for e in occ_entries:
        d = _detail(pkg, e)
        n = norm_occupancy(e["value"])
        occupancy_table.append({**d, "normalized": n})
        if n != "unknown":
            normalized_vals.add(n)
    if len(normalized_vals) > 1:
        findings.append(_finding(
            "A-1", "HIGH",
            "Occupancy designation conflicts across documents: " + " vs ".join(sorted(normalized_vals)),
            [_detail(pkg, e) for e in occ_entries],
            "Occupancy drives homestead treatment, QM analysis, and insurance; conflicting "
            "designations put the file's compliance posture in doubt.",
            "Determine actual intended occupancy; conform the loan application, QM report, and "
            "DOT provisions.",
        ))
    elif len(normalized_vals) == 1 and len(occ_entries) >= 2:
        verified.append(_verified(
            "A-1", f"Occupancy consistent ({next(iter(normalized_vals))}) across {len(occ_entries)} documents."))

    # A-2 Texas homestead
    occupancy_primary = "primary" in normalized_vals
    if occupancy_primary:
        hs_entries = _usable_entries(pkg, "homestead_designation")
        present = [e for e in hs_entries if not _is_negative(e["value"])]
        if present:
            verified.append(_verified("A-2", "Primary residence with homestead designation present."))
        else:
            det = ([_detail(pkg, e) for e in hs_entries] or
                   [_detail(pkg, e) for e in occ_entries])
            findings.append(_finding(
                "A-2", "HIGH",
                "Primary residence without homestead designation (Texas)",
                det,
                "Texas homestead status affects lien validity and foreclosure rights on a primary "
                "residence.",
                "Confirm intended occupancy; if primary, ensure proper homestead designation/"
                "acknowledgment language in the DOT or a homestead affidavit.",
            ))

    # A-3 QM points & fees
    stated = _first_entry(pkg, "points_and_fees_pct", ["qm_report"])
    pf_amount = _first_entry(pkg, "points_and_fees_amount", ["qm_report"])
    limit = _first_entry(pkg, "points_and_fees_limit_pct", ["qm_report"])
    if stated:
        stated_v = parse_percent(stated["value"])
        loan_v = None
        for e in _usable_entries(pkg, "loan_amount", ["qm_report", "promissory_note", "buyer_cd"]):
            loan_v = parse_money(e["value"])
            if loan_v:
                break
        if pf_amount and stated_v is not None and loan_v:
            amt = parse_money(pf_amount["value"])
            if amt is not None:
                computed = (amt / loan_v * 100).quantize(Decimal("0.001"))
                math = (f"Points & fees {fmt_money(amt)} / loan amount {fmt_money(loan_v)} x 100 "
                        f"= {computed}%\nStated on QM report: {stated_v}%")
                if abs(computed - stated_v) > Decimal("0.125"):
                    findings.append(_finding(
                        "A-3", "MEDIUM",
                        f"QM points & fees percentage does not recompute "
                        f"(stated {stated_v}% vs computed {computed}%)",
                        [_detail(pkg, stated, "Stated %"), _detail(pkg, pf_amount, "P&F $")],
                        "The QM analysis may be based on inconsistent inputs.",
                        "Recompute points & fees from the itemization; correct the QM report.",
                        math,
                    ))
                else:
                    verified.append(_verified("A-3", "QM points & fees percentage recomputes from stated amounts.", math))
        if limit and stated_v is not None:
            lim_v = parse_percent(limit["value"])
            if lim_v is not None and stated_v > lim_v:
                findings.append(_finding(
                    "A-3", "HIGH",
                    f"Points & fees ({stated_v}%) exceed the limit stated on the QM report ({lim_v}%)",
                    [_detail(pkg, stated, "Stated %"), _detail(pkg, limit, "Limit %")],
                    "Exceeding the points-and-fees cap defeats QM status.",
                    "Confirm with compliance counsel before funding/purchase.",
                ))

    # A-4 escrow "Other" items
    other_items = _usable_entries(pkg, "escrow_other_items", ["buyer_cd"])
    named = [e for e in other_items if not _is_negative(e["value"])]
    if named:
        findings.append(_finding(
            "A-4", "MEDIUM",
            'Escrow "Other" items identified on the Buyer CD',
            [_detail(pkg, e) for e in named],
            'Non-standard escrow items need identification per the ruleset ("identify Other escrow items").',
            "Confirm each item is intended, disclosed, and priced correctly.",
        ))

    # A-5 notarization on recordable instruments
    for dtype, label in (("deed_of_trust", "Deed of Trust"), ("warranty_deed", "Warranty Deed")):
        if not schema.docs_of_type(pkg, dtype):
            continue
        ents = _usable_entries(pkg, "notarization_present", [dtype])
        if not ents:
            gaps.append({"rule_id": "D-3", "doc": label, "field": "Notarization present",
                         "note": "Not verified — check the acknowledgment/notary block manually (A-5)."})
            continue
        if any(_is_negative(e["value"]) for e in ents):
            findings.append(_finding(
                "A-5", "CRITICAL",
                f"Missing notarization on the {label} (recordable instrument)",
                [_detail(pkg, e) for e in ents],
                "An unnotarized instrument generally cannot be recorded; the lien/conveyance is not "
                "perfected of record.",
                "URGENT — Have the instrument properly acknowledged and re-recorded before closing/funding.",
            ))
        else:
            verified.append(_verified("A-5", f"Notarization present on the {label}."))

    # ---- D-3: required-field gaps per document -------------------------
    for d in pkg.get("documents", []):
        if not d.get("readable", True):
            continue
        req = REQUIRED_FIELDS.get(d.get("type", ""), [])
        for f in req:
            ents = field_entries(pkg, f, d["id"])
            if not ents or all(not usable(e) for e in ents):
                gaps.append({
                    "rule_id": "D-3",
                    "doc": f"{schema.doc_label(pkg, d['id'])} ({d.get('file_name', '')})",
                    "field": FIELD_CATALOG[f]["label"],
                    "note": "Not extracted / marked not found — confirm manually.",
                })

    # de-duplicate gaps
    seen = set()
    unique_gaps = []
    for g in gaps:
        key = (g["doc"], g["field"], g["note"])
        if key not in seen:
            seen.add(key)
            unique_gaps.append(g)
    gaps = unique_gaps

    # unconfirmed extracted fields (review-step accountability)
    unconfirmed = [e for e in pkg.get("fields", []) if usable(e) and e.get("status") == "extracted"]

    findings.sort(key=lambda f: (rules.SEVERITY_RANK[f["severity"]],
                                 rules.RULES[f["rule_id"]]["tier"]))

    counts = {s: 0 for s in rules.SEVERITIES}
    for f in findings:
        counts[f["severity"]] += 1

    return {
        "generated": date.today().isoformat(),
        "deal": pkg.get("deal", {}),
        "disclaimer": DISCLAIMER,
        "findings": findings,
        "verified": verified,
        "review_flags": review_flags,
        "gaps": gaps,
        "counts": counts,
        "occupancy_table": occupancy_table,
        "missing_docs": missing_docs,
        "core_missing_docs": core_missing,
        "documents": [
            {
                "file": d.get("file_name", ""),
                "type": DOC_TYPES.get(d.get("type", "other"), DOC_TYPES["other"])["label"],
                "pages": d.get("pages"),
                "readable": d.get("readable", True),
                "classification": (d.get("classification") or {}),
            }
            for d in pkg.get("documents", [])
        ],
        "unconfirmed_count": len(unconfirmed),
        "usable_field_count": len([e for e in pkg.get("fields", []) if usable(e)]),
        "snapshot": build_snapshot(pkg),
        "followups": build_followups(findings, gaps, review_flags, missing_docs),
    }


# ---------------------------------------------------------------------------
# snapshot + follow-ups
# ---------------------------------------------------------------------------

_SNAPSHOT_SPEC = [
    ("Property address", "property_address", ["buyer_cd", "deed_of_trust", "warranty_deed"]),
    ("Legal description", "legal_description", ["warranty_deed", "deed_of_trust"]),
    ("County / State", "county", ["deed_of_trust", "warranty_deed", "buyer_cd"]),
    ("Borrower(s)", "borrower_names", ["promissory_note", "buyer_cd"]),
    ("Seller / Grantor", "seller_name", ["warranty_deed", "seller_cd"]),
    ("Lender", "lender_name", ["promissory_note", "deed_of_trust", "buyer_cd"]),
    ("Servicer", "servicer_name", ["servicing_agreement"]),
    ("Sale price", "sale_price", ["buyer_cd", "seller_cd", "qm_report"]),
    ("Loan amount (numerals)", "loan_amount", ["promissory_note", "buyer_cd"]),
    ("Principal in words", "principal_words", ["promissory_note"]),
    ("Down payment", "down_payment", ["buyer_cd"]),
    ("Interest rate", "interest_rate", ["promissory_note", "buyer_cd"]),
    ("Term (months)", "term_months", ["promissory_note", "buyer_cd"]),
    ("Monthly payment (P&I)", "monthly_payment_pi", ["promissory_note", "buyer_cd"]),
    ("Maturity date", "maturity_date", ["promissory_note"]),
    ("Closing date", "closing_date", ["buyer_cd", "seller_cd"]),
    ("CD issue date", "cd_issue_date", ["buyer_cd"]),
    ("Occupancy", "occupancy", ["loan_application", "qm_report", "deed_of_trust"]),
    ("QM status", "qm_status", ["qm_report"]),
    ("Points & fees (%)", "points_and_fees_pct", ["qm_report"]),
    ("Escrow account", "escrow_required", ["buyer_cd"]),
]


def build_snapshot(pkg: dict) -> list[dict]:
    rows = []
    for label, field, prefs in _SNAPSHOT_SPEC:
        e = _first_entry(pkg, field, prefs)
        if e is None:
            rows.append({"label": label, "value": "— not extracted —", "doc": "", "page": None,
                         "status": "missing"})
        else:
            d = _detail(pkg, e)
            rows.append({"label": label, "value": d["value"], "doc": d["doc"],
                         "page": d["page"], "status": e.get("status", "extracted")})
    return rows


def build_followups(findings, gaps, review_flags, missing_docs) -> dict:
    crit = [f for f in findings if f["severity"] == "CRITICAL"]
    high = [f for f in findings if f["severity"] == "HIGH"]
    admin = [f for f in findings if f["severity"] in ("MEDIUM", "LOW")]
    docs = []
    for r in review_flags:
        docs.append(f"Manually review unreadable document: {r['file']} ({r['type']}) — {r['note']}")
    for m in missing_docs:
        docs.append(f"Obtain missing expected document: {m}")
    for g in gaps:
        docs.append(f"Confirm manually — {g['doc']}: {g['field']} ({g['note']})")
    return {
        "critical": [f"[{f['rule_id']}] {f['issue']} -> {f['action']}" for f in crit],
        "high": [f"[{f['rule_id']}] {f['issue']} -> {f['action']}" for f in high],
        "documentation": docs,
        "administrative": [f"[{f['rule_id']}] ({f['severity']}) {f['issue']}" for f in admin],
    }
