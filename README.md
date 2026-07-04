# TGP Closing Auditor

Google Drive–connected continuity auditor for Texas Greener Pastures
seller-financed land closing packages. Point it at a Drive closing folder;
it reads each PDF, classifies the documents, extracts the key data points
with page-level citations, has a human confirm the extraction, then runs the
**loan-docs-continuity-review** ruleset (reproduced verbatim in
[`rules/ruleset.md`](rules/ruleset.md)) and produces a severity-sorted,
filterable, exportable findings report.

> **This is a factual continuity check, not legal advice.** Every finding
> cites a rule ID and the source document + page, so anyone — including an
> auditor who did not write the rules — can trace and verify it.

## How it fits together

```
Google Drive folder (one folder = one closing package = one audit run)
        │  Claude Code + Google Drive connector, driven by the
        │  .claude/skills/drive-audit skill  (list folder → read PDFs →
        │  classify → extract with page citations → runs/<deal>/package.json)
        ▼
runs/<deal>/package.json  ←— the single source for one audit run
        │
        ├── REVIEW STEP (required): python -m auditor serve
        │     Web UI shows every extracted value next to its source quote,
        │     document, and page. Confirm / correct / mark not-found.
        ▼
Deterministic audit engine (auditor/engine.py ⇄ rules/ruleset.md)
        │     4 priority tiers + additional checks, exact thresholds,
        │     business-day math shown day by day.
        ▼
Report: web view + self-contained HTML + Markdown export
        └── optional: push summary to monday.com; write report back to Drive
```

The severity logic lives **only** in the engine — Claude does the reading and
extraction (assisted, cited, never guessed); the rules are applied
deterministically so two operators always get the same result.

## Setup

```bash
pip install -r requirements.txt        # flask + pypdf
python -m pytest tests/ -q             # optional: 26 tests, incl. threshold boundaries
```

## Quick start with the demo package

```bash
cp -r examples/demo-package runs/demo
python -m auditor serve                # open http://127.0.0.1:5000
```

The demo is a synthetic deal seeded with both example findings from the
ruleset (Lot 15 vs Lot 16 → CRITICAL; Smith vs Smithe → HIGH) plus a payment
variance, a 4-business-day CD timeline, escrow "Other" items, an unreadable
scanned document, and a missing Loan Application. Use it to train a new
auditor before touching a live file.

## Auditing a real Drive folder

Run **Claude Code in this repo** with the Google Drive connector attached
(the same Google account that can see the closing folder), and say:

> Run the drive-audit skill on
> https://drive.google.com/drive/folders/<FOLDER_ID>

The skill (`.claude/skills/drive-audit/SKILL.md`) walks Claude through:

1. **List** the folder via the Drive connector (`search_files parentId=...`).
2. **Read** each PDF — download + `python -m auditor pdftext` for true
   per-page text. A PDF with no extractable text (scanned image) is marked
   unreadable and the report flags it **"couldn't read — needs manual
   review"**; nothing is ever guessed from it.
3. **Classify & extract** — `python -m auditor ingest` prefills by pattern,
   then Claude verifies/corrects against the page text, citing document +
   page + exact quote for every value. Nothing gets marked "confirmed" —
   that's yours.
4. **You review** — `python -m auditor serve` →
   `http://127.0.0.1:5000/pkg/<deal>/review`. Every value sits beside its
   source quote; fix or confirm each one. The report brands any
   still-unconfirmed value with a caution banner.
5. **Triage on the Findings Board** — `/pkg/<deal>/board` is the color-coded
   working view: severity tiles (count + icon + label) that toggle as filters,
   category chips with identity dots, free-text search, and group-by
   (severity / category / priority tier). Every card carries a severity
   stripe and chip, the conflicting values side by side with document + page
   sources, and an expandable "why it matters & recommended action" drawer.
   Unreadable documents and data gaps appear as NEEDS REVIEW cards so they
   are never out of sight. Exported alongside the report as
   `findings-board-<date>.html`.
6. **Audit & report** — the Report tab (or `python -m auditor audit <deal>`)
   applies the ruleset and renders the report: executive summary, deal
   snapshot with sources, findings sorted CRITICAL-first (color-coded,
   filterable by severity), occupancy cross-check table, day-by-day
   business-day math for the CD timing rule, verified-consistent list, data
   gaps, document inventory (reviewed / unreadable / missing), and follow-up
   actions grouped by urgency. **Export** saves a self-contained
   `continuity-audit-<date>.html` + `.md` into the run folder for the deal
   record; Claude can also `create_file` it back into the Drive folder.
6. **Optional monday.com push** — either set `MONDAY_API_TOKEN` +
   `MONDAY_BOARD_ID` and use the button / `python -m auditor monday <deal>`,
   or run `python -m auditor monday <deal> --payload` and let Claude push the
   payload through the monday.com connector. Never required; when
   unconfigured the app saves the payload and says so.

No manual file uploads anywhere — pointing at the folder is the whole trigger.

### Working without localhost (claude.ai web sessions)

In a remote Claude Code session you can't reach the container's localhost.
The skill then runs the review step in chat: Claude shows the extraction
table (value + document + page + quote), you reply with corrections, and it
applies them to `package.json` before running the audit and sending you the
HTML report file.

## CLI reference

```bash
python -m auditor new <deal> --folder-url <url>     # create a run
python -m auditor pdftext <deal> file.pdf [...]     # per-page text extraction
python -m auditor ingest <deal>                     # classify + prefill fields
python -m auditor serve [--port 5000]               # review UI + report
python -m auditor audit <deal>                      # write report.html/.md
python -m auditor monday <deal> [--payload]         # optional monday.com push
```

All runs live under `runs/` (gitignored — closing docs never land in git).

## Security posture

The web UI is a single-operator localhost tool that serves borrower PII, so it
is hardened against the browser-based attacks that class of tool faces:

- **Loopback only.** Every request is rejected unless its `Host` is a loopback
  address (`127.0.0.1` / `localhost`), which blocks DNS-rebinding attempts to
  read audit data from a malicious tab.
- **CSRF-guarded writes.** State-changing requests (save/confirm extraction,
  add field, monday push) require a same-origin `Origin`/`Referer`, so a
  malicious page can't silently overwrite extracted values, flip fields to
  "confirmed," or trigger a Monday push in your browser.
- **Strict run names.** A run name is validated to `[A-Za-z0-9._-]` before it
  touches the filesystem or a URL, closing path-traversal and HTML/JS-injection
  vectors from an untrusted Drive folder name. `tests/test_webapp_security.py`
  pins all three.

It is still an internal tool — run it on a trusted machine, not exposed to a
network. Real audit data stays in `runs/` (gitignored); nothing is served off
the loopback interface.

## Changing the rules

Edit [`rules/ruleset.md`](rules/ruleset.md) **and** the matching constants in
`auditor/rules.py` / checks in `auditor/engine.py`.
`tests/test_ruleset_sync.py` fails if the two drift apart, and
`tests/test_engine.py` pins the exact threshold boundaries
($100 / $500 / $10, 3-business-day CD rule, ±1-month maturity).
