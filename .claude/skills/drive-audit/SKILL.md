---
name: drive-audit
description: Run a TGP loan-doc continuity audit on a Google Drive closing folder. Use whenever the user pastes a Drive folder link/ID and asks to audit, review, or check a closing package, or says "run the audit on <folder>". Reads every PDF in the folder via the Google Drive connector, classifies and extracts with page-level citations into a package the auditor app can review, then runs the deterministic audit engine (rules/ruleset.md) and delivers the report.
---

# Drive Audit — orchestration for the TGP Closing Auditor

One Drive folder = one closing package = one audit run. You (Claude) do the
Drive reading and assisted extraction; the Python app does the deterministic
rule checks, the human review UI, and the report. Never grade a rule yourself
— the engine owns severity logic so results are consistent for every operator.

## Step 0 — Preconditions

- The Google Drive connector must be available (`mcp__Google_Drive__*` tools;
  load via ToolSearch if deferred). If it is not connected, stop and tell the
  user to connect Google Drive to this Claude session.
- Python 3.10+ with `pip install -r requirements.txt` in this repo.

## Step 1 — Resolve the folder and list documents

1. Accept a Drive folder link or ID. Extract the ID from URLs like
   `https://drive.google.com/drive/folders/<FOLDER_ID>`.
2. List contents: `search_files` with `query: "parentId = '<FOLDER_ID>'"`,
   paginating with `pageToken` until exhausted.
3. Pick a short run name from the folder name (e.g. `lot-15-smith-ranch`).
   **Slugify it**: lower-case, spaces to `-`, and strip everything that is not
   `[A-Za-z0-9._-]`. The Drive folder name is untrusted, and the run name
   becomes a folder and appears in URLs — never pass raw folder text through.
   (`auditor new` rejects unsafe names, so this keeps the step from erroring.)
4. `python -m auditor new <run-name> --folder-url <url> --folder-id <id>`

## Step 2 — Pull each PDF's text with page numbers

For every PDF in the folder:

1. Prefer `download_file_content` (base64) → decode to
   `runs/<run-name>/pdfs/<file>.pdf` → `python -m auditor pdftext <run-name>
   runs/<run-name>/pdfs/<file>.pdf`. This gives true per-page text so every
   extracted field cites a real page number, and it auto-detects scanned
   PDFs (marked unreadable).
2. If download fails, fall back to `read_file_content` and save the text into
   `runs/<run-name>/text/<file>.pdf.pages.json` yourself in the pdftext JSON
   shape (`{"file":..., "num_pages":..., "total_chars":..., "readable":...,
   "pages":[{"page":1,"text":...}]}`). If the connector's text has no page
   boundaries, put everything on page 1 and say so in the field quotes —
   never invent page numbers.
3. **Scanned/unreadable documents:** if a PDF yields almost no text, do NOT
   transcribe or guess its contents. Leave it marked `readable: false`; the
   engine flags it "couldn't read — needs manual review".

Non-PDF files (images, spreadsheets): list them for the user, mark as
`other`, and note they were not analyzed.

## Step 3 — Classify and extract (assisted, cited, never guessed)

1. `python -m auditor ingest <run-name>` — regex classification + prefill.
2. Then IMPROVE the package yourself: open `runs/<run-name>/package.json` and
   the page texts, and for each document verify/fix:
   - `type` (buyer_cd, seller_cd, promissory_note, deed_of_trust,
     warranty_deed, loan_application, qm_report, servicing_agreement, ...).
     Buyer vs Seller CD: the buyer CD has Loan Terms/Projected Payments; a
     seller-only CD does not.
   - Field entries: correct values the regexes got wrong, add ones they
     missed (the field catalog is in `auditor/schema.py`). For every entry
     set `source.page` to the actual page and `source.quote` to the exact
     text you read. Keep `status: "extracted"` and set `extracted_by:
     "assistant"` — do NOT mark fields confirmed; only the human does that.
   - If a value genuinely is not in the document, add the entry with
     `status: "not_found"` and empty value so the gap is documented.
   - Legal descriptions and party names: copy EXACT text, character for
     character — the engine compares them verbatim.

## Step 4 — Human review (required before the report is final)

- Local session (user can reach localhost): run
  `python -m auditor serve` and send the user to
  `http://127.0.0.1:5000/pkg/<run-name>/review` to confirm/correct each field.
- Remote session (no localhost access): present the extraction as a chat
  table — per document: field, value, page, quote — and ask the user to
  reply with corrections. Apply corrections to package.json setting
  `status: "corrected"`/`"confirmed"` accordingly.
- Never skip this step silently. If the user explicitly says "just run it",
  proceed but tell them the report will carry an "extraction not fully
  confirmed" banner (the engine adds it automatically).

## Step 5 — Audit and deliver

1. `python -m auditor audit <run-name>` — writes
   `runs/<run-name>/continuity-audit-<date>.html` and `.md`.
2. Deliver the HTML report file to the user (SendUserFile in remote
   sessions). Summarize in chat: property, severity counts, top
   CRITICAL/HIGH items — plain language.
3. Offer (do not do automatically):
   - **Write the report back to the Drive folder**: `create_file` with the
     closing folder as parent.
   - **Push the summary to monday.com** (optional step): run
     `python -m auditor monday <run-name> --payload`, then create the item
     with the monday.com connector tools (`create_item` on the user's deals
     board, then `create_update` with the payload's `summary`). If the user
     has MONDAY_API_TOKEN/MONDAY_BOARD_ID configured, `python -m auditor
     monday <run-name>` pushes directly instead.

## Hard rules

- Every value you write into package.json must carry the source document and
  page; quote what you read.
- Never fabricate a value, a page number, or a classification. Unknown →
  `not_found` / `other` / `readable: false`.
- Severity, thresholds, and business-day math belong to the engine
  (rules/ruleset.md). Do not editorialize severities in your summary.
- This is a factual continuity check, not legal advice — keep that line in
  any summary you write.
