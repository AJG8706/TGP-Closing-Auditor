# TGP Loan Docs Continuity Ruleset

This file is the **single source of truth** for the audit engine. Every finding the
tool produces cites a Rule ID defined in Appendix A, and every Rule ID traces back to
the skill text reproduced verbatim in Part 1. If the ruleset ever changes, edit this
file **and** keep `auditor/rules.py` in sync (the test suite cross-checks the two).

- Part 1 — the `loan-docs-continuity-review` skill, verbatim (the ruleset).
- Appendix A — Rule ID map: which engine check implements which line of the skill.
- Appendix B — engine interpretations for cases the skill does not explicitly grade
  (sub-threshold variances, unparseable values). These are clearly labeled as
  interpretations and never override Part 1.

---

# Part 1 — Ruleset (verbatim)

---
name: loan-docs-continuity-review
description: Comprehensive loan document continuity review for seller-financed real estate transactions. Analyzes closing documents to identify inconsistencies across property descriptions, loan terms, party names, dates, and regulatory compliance. Use when reviewing loan files, checking closing documents, or verifying transaction consistency for seller-financed land deals.
---

# Loan Docs Continuity Review

## Purpose

Perform comprehensive loan document continuity review for seller-financed land transactions. Cross-reference all closing documents to identify inconsistencies, compliance gaps, and potential issues affecting enforceability, recording quality, or regulatory compliance.

## When to Use This Skill

Use this skill when:
- User requests loan document review or continuity check
- User uploads multiple loan closing documents
- User asks to verify consistency across transaction documents
- User mentions checking a loan file or closing package

## Workflow

### 1. Document Discovery
Identify and classify all documents:
- Buyer Closing Disclosure (CD)
- Seller Closing Disclosure (CD)
- Promissory Note
- Deed of Trust (DOT)
- Warranty Deed
- Loan Application (1003/URLA)
- QM Report
- Servicing Agreement
- Other documents (homestead affidavit, insurance, title commitment)

### 2. Data Extraction
Extract key data points from each document, tracking sources (document name and page number):

**Property Information:**
- Street address
- Complete legal description (Lot, Block, Subdivision, recording references)
- County and state

**Parties:**
- Borrower/buyer names (exact spelling)
- Seller/grantor entity name
- Lender/mortgagee name
- Servicer (if applicable)

**Loan Terms:**
- Sale price
- Loan amount (numeric AND in words from Note)
- Down payment
- Interest rate and type
- Term in months
- Monthly payment (P&I)
- Maturity date

**Dates:**
- Closing/consummation date
- Instrument execution dates
- CD issue and receipt dates

**Compliance:**
- Occupancy designation
- QM status and points & fees percentage
- Escrow account details

### 3. Consistency Analysis

Analyze in this priority order:

**PRIORITY 1: Property Descriptions (HIGHEST)**
- Legal description must EXACTLY match between Deed of Trust and Warranty Deed
- Street address consistency across all documents
- **CRITICAL if**: Wrong lot number, different subdivision, legal description affects boundaries
- **HIGH if**: Missing recording info, incomplete legal description

**PRIORITY 2: Dollar Amounts**
- Principal in words must match principal in numerals (Note)
- Sale price must match across Buyer CD, Seller CD, QM Report
- Monthly payment verification
- **CRITICAL if**: Principal discrepancy >$100, words≠numerals, sale price mismatch >$500
- **HIGH if**: Monthly payment off >$10/month

**PRIORITY 3: Party Names**
- Borrower name spelling consistency
- Lender/seller entity name consistency
- **CRITICAL if**: Completely different person, wrong lender entity
- **HIGH if**: Spelling variation (Smith vs Smithe), missing middle initial

**PRIORITY 4: Dates**
- Instruments must NOT post-date closing
- CD must be delivered 3+ business days before closing (TILA requirement)
- Maturity date verification
- **CRITICAL if**: Post-dated instruments, CD <3 business days, maturity wrong >1 month
- **HIGH if**: Instrument dates don't match closing date

**ADDITIONAL CHECKS:**
- Occupancy: Cross-check loan application, QM report, DOT provisions
- Homestead (Texas): Primary residence should have homestead designation
- QM: Verify points & fees calculation
- Escrow: Identify "Other" escrow items
- Recording: Check signatures, notarization

### 4. Report Generation

Create a professional report with:

**Executive Summary:**
- Property address and transaction details
- Sale price, loan amount, rate, term
- Count of findings by severity

**Deal Snapshot Table:**
All key data points with source references

**Findings Table (sorted by severity):**
For each finding:
- Severity: CRITICAL / HIGH / MEDIUM / LOW
- Category: Property / Amounts / Parties / Dates / Compliance
- Issue: Clear description
- Details: Specific values with document and page references
- Impact: Why this matters
- Recommended Action: Steps to resolve

**Occupancy Cross-Check:**
Table of occupancy designations from each document

**Recommended Follow-Up Actions:**
- Critical corrections (immediate)
- High-priority reconciliations
- Documentation requirements
- Administrative items

## Severity Levels

**CRITICAL** (Cannot close/purchase until resolved):
- Wrong property or lot number
- Principal words ≠ numerals or discrepancy >$100
- Completely different person as borrower
- Instruments dated after closing
- Missing notarization on recordable instruments
- CD delivered <3 business days before closing
- Maturity date wrong by >1 month

**HIGH** (Resolve before file completion):
- Name spelling variations
- Monthly payment off >$10/month
- Missing/incomplete legal description elements
- Instrument dates not matching closing
- Primary residence without homestead designation

**MEDIUM** (Reconcile if time permits):
- Legal description formatting differences
- Escrow variances
- CD timeline 4-5 business days

**LOW** (Informational):
- Capitalization differences
- Address abbreviations
- Rounding <$1

## Output Requirements

- Always cite specific document and page number for every data point
- Use exact quotes for legal descriptions and party names
- Show calculation work for dollar amounts and dates
- Be objective and factual - not legal advice
- Present CRITICAL findings first
- Document which files were reviewed and which are missing

## Examples

### Example Finding - CRITICAL

```
Severity: CRITICAL
Category: Property Description
Issue: Legal description lot number discrepancy
Details:
  - Deed of Trust (Page 1): "Lot 15, Block 2, Smith Ranch Addition..."
  - Warranty Deed (Page 1): "Lot 16, Block 2, Smith Ranch Addition..."
Impact: Deed conveys different property than DOT secures. Lien not properly perfected against intended property.
Recommended Action: URGENT - Verify correct lot number with title company. Correct and re-record erroneous document before closing.
```

### Example Finding - HIGH

```
Severity: HIGH
Category: Party Names
Issue: Borrower name spelling inconsistency
Details:
  - Buyer CD (Page 1): "John A. Smith"
  - Note (Page 1): "John A. Smithe"
  - Difference: Spelling variation in last name
Impact: May affect note negotiability and assignment.
Recommended Action: Verify correct spelling. If "Smith" is correct, obtain corrective affidavit or re-execute Note.
```

---

# Appendix A — Rule ID map

| Rule ID | Skill source | Check | Severity per Part 1 |
|---|---|---|---|
| P1-1 | Priority 1 | Legal description exact match, Deed of Trust vs Warranty Deed | CRITICAL: wrong lot number, different subdivision, boundary-affecting difference. HIGH: missing recording info / incomplete legal description. MEDIUM: formatting-only differences. |
| P1-2 | Priority 1 | Street address consistency across all documents | CRITICAL: different property (street number/name differ). MEDIUM: city/ZIP inconsistency. LOW: abbreviation or capitalization differences only. |
| P2-1 | Priority 2 | Principal in words vs numerals on the Note | CRITICAL: words ≠ numerals (any amount). |
| P2-2 | Priority 2 / Severity levels | Principal (loan amount) consistency across documents | CRITICAL: discrepancy > $100.00. |
| P2-3 | Priority 2 | Sale price across Buyer CD, Seller CD, QM Report | CRITICAL: mismatch > $500.00. |
| P2-4 | Priority 2 | Monthly payment (P&I) verification across documents | HIGH: off > $10.00/month. |
| P3-1 | Priority 3 | Borrower name consistency across all documents | CRITICAL: completely different person. HIGH: spelling variation or missing middle initial. LOW: capitalization only. |
| P3-2 | Priority 3 | Lender/seller entity name consistency | CRITICAL: wrong entity. HIGH: spelling variation. LOW: capitalization/punctuation only. |
| P4-1 | Priority 4 | Instrument execution date after closing date | CRITICAL. |
| P4-2 | Priority 4 | Instrument execution date differs from closing date (not after) | HIGH. |
| P4-3 | Priority 4 | CD delivered 3+ business days before closing (TILA). Business-day math is shown day by day. | CRITICAL: < 3 business days. MEDIUM: 4–5 business days (per Part 1 severity list). 3 business days: passes, shown as verified. |
| P4-4 | Priority 4 | Maturity date verification against closing date + term (calculation shown) | CRITICAL: wrong by > 1 month. |
| A-1 | Additional checks | Occupancy cross-check: loan application vs QM report vs DOT provisions (vs CD if stated) | HIGH if designations conflict (a primary/investment conflict is a compliance-posture inconsistency). |
| A-2 | Additional checks / Severity levels | Texas homestead: primary residence should have homestead designation | HIGH: primary residence without homestead designation. |
| A-3 | Additional checks | QM points & fees calculation verified (stated % vs computed %) | MEDIUM: stated percentage does not recompute from the stated dollar amounts. HIGH: points & fees exceed the limit stated in the QM report itself (confirm with compliance counsel). |
| A-4 | Additional checks / Severity levels | Escrow: identify "Other" escrow items; escrow variances | MEDIUM. |
| A-5 | Additional checks / Severity levels | Recording: notarization present on recordable instruments (DOT, Warranty Deed) | CRITICAL: missing notarization. |
| D-1 | Output requirements / build spec | Document could not be read (no extractable text) | NEEDS REVIEW flag — never guessed, never graded, surfaced at the top of the report. |
| D-2 | Output requirements | Expected document type missing from the package | Documentation requirement (listed in inventory and follow-ups). |
| D-3 | Output requirements | Required field not found / not confirmed | Data-gap flag (NEEDS REVIEW), so a missing value never silently produces a clean result. |

## Appendix B — Engine interpretations (labeled, not part of the verbatim ruleset)

Part 1 defines the thresholds; it does not grade every sub-threshold variance. The
engine handles those as follows, always showing the math so the auditor can judge:

- **Sub-threshold dollar variances** (principal ≤ $100, sale price ≤ $500, payment ≤ $10,
  but not zero): reported as **MEDIUM** ("Reconcile if time permits") when ≥ $1, and
  **LOW** ("Rounding <$1") when under $1. Thresholds are strict: a discrepancy of
  exactly $100.00 / $500.00 / $10.00 is *not* CRITICAL/HIGH ("> $100" means greater than).
- **Maturity within ±1 month** of the computed expectation: verified OK, math shown.
- **Amount-in-words that cannot be parsed**: never guessed — raised as a D-3 data gap
  for manual review.
- **Name similarity**: after normalizing case, punctuation, and entity suffixes
  (LLC/L.L.C. etc.), values that differ only in capitalization/punctuation are LOW;
  values whose normalized similarity is high (small edit distance, same person
  plausibly intended — e.g. Smith vs Smithe, or a missing middle initial) are HIGH;
  low-similarity values are CRITICAL (completely different person/entity). The
  side-by-side values are always printed so a human confirms the classification.
- **CD timing of 6+ business days**: passes (Part 1 flags only <3 and 4–5); the
  day-by-day math is still shown.
- **Business day** (for P4-3): every calendar day except Sundays and U.S. federal
  holidays — the TILA/Reg Z "precise" business-day definition used for CD waiting
  periods. The holidays used in the calculation are listed in the report.

*This tool performs a factual continuity check. It is not legal advice.*
