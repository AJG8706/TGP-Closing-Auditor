"""Rule constants and metadata — mirrors rules/ruleset.md Appendix A.

Do not change thresholds or severities here without updating rules/ruleset.md;
tests/test_ruleset_sync.py cross-checks the two.
"""

from decimal import Decimal

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}

SEVERITY_MEANING = {
    "CRITICAL": "Cannot close/purchase until resolved",
    "HIGH": "Resolve before file completion",
    "MEDIUM": "Reconcile if time permits",
    "LOW": "Informational",
}

# Dollar/date thresholds — verbatim from the ruleset. Strict comparisons:
# "> $100" means a discrepancy of exactly $100.00 is NOT critical.
THRESHOLD_PRINCIPAL = Decimal("100")     # P2-2: principal discrepancy > $100 -> CRITICAL
THRESHOLD_SALE_PRICE = Decimal("500")    # P2-3: sale price mismatch > $500 -> CRITICAL
THRESHOLD_PAYMENT = Decimal("10")        # P2-4: monthly payment off > $10 -> HIGH
ROUNDING_LOW = Decimal("1")              # sub-$1 differences -> LOW (rounding)
CD_MIN_BUSINESS_DAYS = 3                 # P4-3: CD delivered < 3 business days -> CRITICAL
CD_MEDIUM_RANGE = (4, 5)                 # P4-3: 4-5 business days -> MEDIUM
MATURITY_TOLERANCE_DAYS = 32             # P4-4: wrong by > 1 month -> CRITICAL

CATEGORY = {
    "P1": "Property",
    "P2": "Amounts",
    "P3": "Parties",
    "P4": "Dates",
    "A": "Compliance",
    "D": "Documentation",
}

RULES = {
    "P1-1": {
        "tier": 1, "category": "Property",
        "title": "Legal description match: Deed of Trust vs Warranty Deed",
    },
    "P1-2": {
        "tier": 1, "category": "Property",
        "title": "Street address consistency across all documents",
    },
    "P2-1": {
        "tier": 2, "category": "Amounts",
        "title": "Principal in words vs numerals (Note)",
    },
    "P2-2": {
        "tier": 2, "category": "Amounts",
        "title": "Principal/loan amount consistency across documents",
    },
    "P2-3": {
        "tier": 2, "category": "Amounts",
        "title": "Sale price across Buyer CD, Seller CD, QM Report",
    },
    "P2-4": {
        "tier": 2, "category": "Amounts",
        "title": "Monthly payment (P&I) verification",
    },
    "P3-1": {
        "tier": 3, "category": "Parties",
        "title": "Borrower name consistency",
    },
    "P3-2": {
        "tier": 3, "category": "Parties",
        "title": "Lender/seller entity name consistency",
    },
    "P4-1": {
        "tier": 4, "category": "Dates",
        "title": "Instrument post-dates closing",
    },
    "P4-2": {
        "tier": 4, "category": "Dates",
        "title": "Instrument date differs from closing date",
    },
    "P4-3": {
        "tier": 4, "category": "Dates",
        "title": "CD delivered 3+ business days before closing (TILA)",
    },
    "P4-4": {
        "tier": 4, "category": "Dates",
        "title": "Maturity date verification",
    },
    "A-1": {
        "tier": 5, "category": "Compliance",
        "title": "Occupancy cross-check",
    },
    "A-2": {
        "tier": 5, "category": "Compliance",
        "title": "Texas homestead designation",
    },
    "A-3": {
        "tier": 5, "category": "Compliance",
        "title": "QM points & fees calculation",
    },
    "A-4": {
        "tier": 5, "category": "Compliance",
        "title": 'Escrow "Other" items',
    },
    "A-5": {
        "tier": 5, "category": "Compliance",
        "title": "Notarization on recordable instruments",
    },
    "D-1": {
        "tier": 0, "category": "Documentation",
        "title": "Document could not be read — needs manual review",
    },
    "D-2": {
        "tier": 0, "category": "Documentation",
        "title": "Expected document missing from package",
    },
    "D-3": {
        "tier": 0, "category": "Documentation",
        "title": "Required data point not found — needs manual review",
    },
}
