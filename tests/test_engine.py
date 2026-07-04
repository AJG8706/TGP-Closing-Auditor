"""Engine tests: exact threshold boundaries from the ruleset + demo package."""

import json
from pathlib import Path

from auditor import engine, schema

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo-package"


def _mk(doc_specs, field_specs):
    pkg = schema.new_package("test")
    for doc_id, dtype, readable in doc_specs:
        pkg["documents"].append({
            "id": doc_id, "type": dtype, "file_name": f"{doc_id}.pdf",
            "drive_file_id": "", "pages": 1, "readable": readable,
            "classification": {"by": "test", "confidence": "high", "evidence": ""},
            "notes": "",
        })
    for doc_id, field, value in field_specs:
        pkg["fields"].append({
            "id": f"{doc_id}.{field}", "field": field, "doc_id": doc_id,
            "label": field, "value": value,
            "source": {"doc_id": doc_id, "page": 1, "quote": value},
            "status": "confirmed", "confidence": "high", "extracted_by": "test",
        })
    return pkg


def _rules_hit(result, rule_id, severity=None):
    return [f for f in result["findings"]
            if f["rule_id"] == rule_id and (severity is None or f["severity"] == severity)]


# ---- P2 thresholds are strict (">"), per the ruleset -----------------------

def test_principal_100_boundary():
    base = [("note", "promissory_note", True), ("cd", "buyer_cd", True)]
    # exactly $100 apart -> NOT critical
    r = engine.run_audit(_mk(base, [("note", "loan_amount", "$124,000.00"),
                                    ("cd", "loan_amount", "$124,100.00")]))
    assert not _rules_hit(r, "P2-2", "CRITICAL")
    assert _rules_hit(r, "P2-2", "MEDIUM")
    # $100.01 apart -> CRITICAL
    r = engine.run_audit(_mk(base, [("note", "loan_amount", "$124,000.00"),
                                    ("cd", "loan_amount", "$124,100.01")]))
    assert _rules_hit(r, "P2-2", "CRITICAL")


def test_sale_price_500_boundary():
    base = [("bcd", "buyer_cd", True), ("scd", "seller_cd", True)]
    r = engine.run_audit(_mk(base, [("bcd", "sale_price", "$155,000.00"),
                                    ("scd", "sale_price", "$155,500.00")]))
    assert not _rules_hit(r, "P2-3", "CRITICAL")
    r = engine.run_audit(_mk(base, [("bcd", "sale_price", "$155,000.00"),
                                    ("scd", "sale_price", "$155,500.01")]))
    assert _rules_hit(r, "P2-3", "CRITICAL")


def test_payment_10_boundary_and_rounding_low():
    base = [("note", "promissory_note", True), ("cd", "buyer_cd", True)]
    r = engine.run_audit(_mk(base, [("note", "monthly_payment_pi", "$1,313.62"),
                                    ("cd", "monthly_payment_pi", "$1,323.62")]))
    assert not _rules_hit(r, "P2-4", "HIGH")          # exactly $10 -> not HIGH
    r = engine.run_audit(_mk(base, [("note", "monthly_payment_pi", "$1,313.62"),
                                    ("cd", "monthly_payment_pi", "$1,323.63")]))
    assert _rules_hit(r, "P2-4", "HIGH")
    r = engine.run_audit(_mk(base, [("note", "monthly_payment_pi", "$1,313.62"),
                                    ("cd", "monthly_payment_pi", "$1,313.99")]))
    assert _rules_hit(r, "P2-4", "LOW")               # <$1 -> rounding LOW


def test_words_vs_numerals_any_mismatch_critical():
    pkg = _mk([("note", "promissory_note", True)],
              [("note", "loan_amount", "$124,050.00"),
               ("note", "principal_words", "One Hundred Twenty-Four Thousand and No/100 Dollars")])
    r = engine.run_audit(pkg)
    assert _rules_hit(r, "P2-1", "CRITICAL")


def test_unparseable_words_is_gap_not_finding():
    pkg = _mk([("note", "promissory_note", True)],
              [("note", "loan_amount", "$124,000.00"),
               ("note", "principal_words", "as set forth in Exhibit A Dollars")])
    r = engine.run_audit(pkg)
    assert not _rules_hit(r, "P2-1")
    assert any("P2-1" in g["note"] or "words" in g["note"].lower() for g in r["gaps"])


# ---- P4 dates ----------------------------------------------------------------

def test_cd_timing_bands():
    base = [("cd", "buyer_cd", True)]
    def run(issued):
        return engine.run_audit(_mk(base, [("cd", "closing_date", "05/16/2025"),
                                           ("cd", "cd_issue_date", issued)]))
    # Wed 5/14 -> Thu(1) Fri(2) = 2 -> CRITICAL
    assert _rules_hit(run("05/14/2025"), "P4-3", "CRITICAL")
    # Tue 5/13 -> Wed Thu Fri = 3 -> verified, no finding
    r = run("05/13/2025")
    assert not _rules_hit(r, "P4-3")
    assert any(v["rule_id"] == "P4-3" for v in r["verified"])
    # Mon 5/12 -> 4 -> MEDIUM per ruleset
    assert _rules_hit(run("05/12/2025"), "P4-3", "MEDIUM")


def test_post_dated_instrument_critical_and_offdate_high():
    base = [("cd", "buyer_cd", True), ("dot", "deed_of_trust", True)]
    r = engine.run_audit(_mk(base, [("cd", "closing_date", "05/16/2025"),
                                    ("dot", "execution_date", "May 20, 2025")]))
    assert _rules_hit(r, "P4-1", "CRITICAL")
    r = engine.run_audit(_mk(base, [("cd", "closing_date", "05/16/2025"),
                                    ("dot", "execution_date", "May 14, 2025")]))
    assert _rules_hit(r, "P4-2", "HIGH")


def test_maturity_off_by_more_than_one_month_critical():
    base = [("cd", "buyer_cd", True), ("note", "promissory_note", True)]
    fields = [("cd", "closing_date", "05/16/2025"),
              ("note", "term_months", "180"),
              ("note", "maturity_date", "September 1, 2040")]
    r = engine.run_audit(_mk(base, fields))
    assert _rules_hit(r, "P4-4", "CRITICAL")


# ---- documentation flags ------------------------------------------------------

def test_unreadable_doc_flagged_never_analyzed():
    pkg = _mk([("svc", "servicing_agreement", False)], [])
    r = engine.run_audit(pkg)
    assert len(r["review_flags"]) == 1
    assert r["review_flags"][0]["rule_id"] == "D-1"


def test_missing_expected_docs_listed():
    pkg = _mk([("note", "promissory_note", True)], [])
    r = engine.run_audit(pkg)
    assert "Buyer Closing Disclosure" in r["missing_docs"]
    assert "Warranty Deed" in r["missing_docs"]


# ---- demo package end-to-end ----------------------------------------------

def test_demo_package_expected_findings():
    pkg = schema.load_package(DEMO)
    r = engine.run_audit(pkg)
    hits = {(f["rule_id"], f["severity"]) for f in r["findings"]}
    assert ("P1-1", "CRITICAL") in hits      # Lot 15 vs Lot 16 (skill example 1)
    assert ("P3-1", "HIGH") in hits          # Smith vs Smithe (skill example 2)
    assert ("P2-4", "HIGH") in hits          # payment off $11.38
    assert ("P4-3", "MEDIUM") in hits        # CD timeline 4 business days
    assert ("A-4", "MEDIUM") in hits         # escrow Other items
    assert ("P1-2", "LOW") in hits           # CR vs County Road abbreviation
    assert ("P3-2", "LOW") in hits           # LLC vs L.L.C.
    assert r["counts"]["CRITICAL"] == 1
    # findings sorted CRITICAL first
    sevs = [f["severity"] for f in r["findings"]]
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    assert sevs == sorted(sevs, key=order.__getitem__)
    # unreadable servicing agreement flagged; loan application missing
    assert any("Servicing" in f["file"] for f in r["review_flags"])
    assert "Loan Application (1003/URLA)" in r["missing_docs"]
    # verified checks include the words-vs-numerals math and maturity math
    vr = {v["rule_id"] for v in r["verified"]}
    assert {"P2-1", "P2-3", "P4-1", "P4-4", "A-1", "A-5"} <= vr
    # exactly one unconfirmed field (the QM P&I) drives the caution banner
    assert r["unconfirmed_count"] == 1


def test_demo_report_renders():
    from auditor import report
    pkg = schema.load_package(DEMO)
    r = engine.run_audit(pkg)
    html = report.render_html(r)
    assert "Lot 16" in html and "CRITICAL" in html and "sev-filters" in html
    assert "not legal advice" in html.lower()
    md = report.render_markdown(r)
    assert "## Findings" in md and "Smithe" in md


def test_monday_payload():
    from auditor import monday_push
    pkg = schema.load_package(DEMO)
    r = engine.run_audit(pkg)
    p = monday_push.build_payload(r)
    assert "CRITICAL" in p["status"]
    assert p["counts"]["CRITICAL"] == 1
    assert "1451 County Road 4061" in p["property"]
