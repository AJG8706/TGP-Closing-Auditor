"""Cross-check that the coded thresholds match rules/ruleset.md."""

from decimal import Decimal
from pathlib import Path

from auditor import rules

RULESET = (Path(__file__).resolve().parents[1] / "rules" / "ruleset.md").read_text(encoding="utf-8")


def test_thresholds_match_ruleset_text():
    assert rules.THRESHOLD_PRINCIPAL == Decimal("100")
    assert rules.THRESHOLD_SALE_PRICE == Decimal("500")
    assert rules.THRESHOLD_PAYMENT == Decimal("10")
    assert "Principal discrepancy >$100" in RULESET
    assert "sale price mismatch >$500" in RULESET
    assert "off >$10/month" in RULESET
    assert "3+ business days" in RULESET
    assert "CD timeline 4-5 business days" in RULESET
    assert "Maturity date wrong by >1 month" in RULESET


def test_every_engine_rule_documented():
    for rule_id in rules.RULES:
        assert rule_id in RULESET, f"{rule_id} missing from rules/ruleset.md Appendix A"


def test_severity_meanings_verbatim():
    assert rules.SEVERITY_MEANING["CRITICAL"] == "Cannot close/purchase until resolved"
    assert rules.SEVERITY_MEANING["HIGH"] == "Resolve before file completion"
    assert rules.SEVERITY_MEANING["MEDIUM"] == "Reconcile if time permits"
    assert rules.SEVERITY_MEANING["LOW"] == "Informational"
