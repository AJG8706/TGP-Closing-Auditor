"""Optional monday.com push — audit summary to a board. Never a hard dependency.

Two ways to use it:
  1. Direct API: set MONDAY_API_TOKEN and MONDAY_BOARD_ID (env or package.json
     "monday" section), then `python -m auditor monday <run>` or the button in
     the web UI. Creates an item named for the deal and posts the summary as
     an update on that item (no column mapping required to be useful).
  2. Via Claude: `python -m auditor monday <run> --payload` prints the payload
     JSON; the drive-audit skill hands it to the monday.com connector tools.

If neither token nor board is configured, this module only builds the payload.
"""

from __future__ import annotations

import json
import os
import urllib.request

API_URL = "https://api.monday.com/v2"


def build_payload(result: dict) -> dict:
    deal = result.get("deal", {})
    counts = result["counts"]
    prop = ""
    for r in result.get("snapshot", []):
        if r["label"] == "Property address" and r["value"] != "— not extracted —":
            prop = r["value"]
            break
    needs_review = len(result.get("review_flags", [])) + len(result.get("gaps", []))
    if counts["CRITICAL"]:
        status = "CRITICAL findings — do not close until resolved"
    elif counts["HIGH"]:
        status = "HIGH findings — resolve before file completion"
    elif needs_review:
        status = "Clean so far — manual-review items outstanding"
    else:
        status = "Clean — no findings"
    summary_lines = [
        f"Continuity audit — {deal.get('name', '')} ({result['generated']})",
        f"Property: {prop or 'n/a'}",
        f"Findings: {counts['CRITICAL']} CRITICAL / {counts['HIGH']} HIGH / "
        f"{counts['MEDIUM']} MEDIUM / {counts['LOW']} LOW; {needs_review} need manual review",
        f"Status: {status}",
        "Top items:",
    ]
    for f in result["findings"][:5]:
        summary_lines.append(f"  [{f['severity']}] {f['issue']}")
    if not result["findings"]:
        summary_lines.append("  (none)")
    return {
        "item_name": f"{deal.get('name', 'Deal')} — Continuity Audit {result['generated']}",
        "property": prop,
        "status": status,
        "counts": counts,
        "needs_review": needs_review,
        "summary": "\n".join(summary_lines),
    }


def _gql(token: str, query: str, variables: dict) -> dict:
    req = urllib.request.Request(
        API_URL,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": token, "Content-Type": "application/json",
                 "API-Version": "2024-10"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.loads(resp.read().decode())
    if out.get("errors"):
        raise RuntimeError(f"monday.com API error: {out['errors']}")
    return out["data"]


def push(result: dict, pkg: dict | None = None) -> dict:
    """Create the item + summary update. Returns {item_id, board_id, item_name}."""
    monday_cfg = (pkg or {}).get("monday", {}) if pkg else {}
    token = os.environ.get("MONDAY_API_TOKEN", "")
    board_id = os.environ.get("MONDAY_BOARD_ID", "") or str(monday_cfg.get("board_id") or "")
    if not token:
        raise RuntimeError("MONDAY_API_TOKEN is not set — monday push is optional and currently "
                           "unconfigured. Use --payload to get the JSON for a connector push instead.")
    if not board_id:
        raise RuntimeError("MONDAY_BOARD_ID is not set (env or package.json monday.board_id).")

    payload = build_payload(result)
    data = _gql(token,
                """mutation ($board: ID!, $name: String!) {
                     create_item (board_id: $board, item_name: $name) { id }
                   }""",
                {"board": board_id, "name": payload["item_name"]})
    item_id = data["create_item"]["id"]
    _gql(token,
         """mutation ($item: ID!, $body: String!) {
              create_update (item_id: $item, body: $body) { id }
            }""",
         {"item": item_id, "body": payload["summary"]})
    return {"item_id": item_id, "board_id": board_id, "item_name": payload["item_name"]}
