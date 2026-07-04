"""Report rendering: self-contained HTML (filterable, color-coded) + Markdown.

The HTML export is a single file with no external resources, suitable for the
deal record. Structure follows the ruleset's report requirements: executive
summary, deal snapshot with sources, severity-sorted findings (CRITICAL
first), occupancy cross-check, follow-up actions grouped by urgency, document
inventory including unreadable/missing documents, and the disclaimer.
"""

from __future__ import annotations

import html as _html
from datetime import date

SEV_COLORS = {
    "CRITICAL": ("#8f1616", "#fdecec"),
    "HIGH": ("#9a4d00", "#fff3e5"),
    "MEDIUM": ("#8a6d00", "#fdf7e0"),
    "LOW": ("#3c4a5a", "#eef2f6"),
}

SEV_MEANING = {
    "CRITICAL": "Cannot close/purchase until resolved",
    "HIGH": "Resolve before file completion",
    "MEDIUM": "Reconcile if time permits",
    "LOW": "Informational",
}


def e(s) -> str:
    return _html.escape(str(s if s is not None else ""))


def _src(doc, page) -> str:
    if not doc:
        return ""
    p = f", p.{page}" if page else ""
    return f"{doc}{p}"


def render_html(result: dict, embedded_note: str = "") -> str:
    deal = result.get("deal", {})
    counts = result["counts"]
    findings = result["findings"]

    snapshot_get = {r["label"]: r for r in result["snapshot"]}

    def snap(label):
        r = snapshot_get.get(label)
        return r["value"] if r and r["value"] != "— not extracted —" else "—"

    parts: list[str] = []
    A = parts.append

    A(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Continuity Audit — {e(deal.get('name', ''))}</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: Georgia, 'Times New Roman', serif; margin: 0; background: #f5f4f0; color: #1d232b; }}
  .wrap {{ max-width: 980px; margin: 0 auto; padding: 28px 20px 80px; }}
  header.rpt {{ border-bottom: 3px double #1d232b; padding-bottom: 14px; margin-bottom: 20px; }}
  h1 {{ font-size: 26px; margin: 0 0 4px; }}
  h2 {{ font-size: 19px; margin: 34px 0 10px; border-bottom: 1px solid #c9c4b8; padding-bottom: 5px; }}
  .meta, .small {{ font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 13px; color: #555; }}
  .disclaimer {{ background: #eef1f5; border: 1px solid #c6cedb; border-radius: 6px; padding: 10px 14px;
                 font-family: Arial, sans-serif; font-size: 13px; margin: 14px 0; }}
  .banner {{ border-radius: 6px; padding: 12px 16px; margin: 12px 0; font-family: Arial, sans-serif; font-size: 14px; }}
  .banner.review {{ background: #fff3e5; border: 2px solid #d97706; }}
  .banner.warn {{ background: #fdf7e0; border: 1px solid #caa53d; }}
  table {{ border-collapse: collapse; width: 100%; font-family: Arial, sans-serif; font-size: 13.5px; background: #fff; }}
  th, td {{ border: 1px solid #d7d2c6; padding: 7px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #ece9e1; font-weight: 600; }}
  .num {{ text-align: right; }}
  .sev {{ display: inline-block; font-family: Arial, sans-serif; font-weight: 700; font-size: 12px;
          letter-spacing: .4px; border-radius: 4px; padding: 2px 9px; }}
  .counts {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 14px 0; font-family: Arial, sans-serif; }}
  .count-card {{ border-radius: 8px; padding: 10px 16px; min-width: 120px; border: 1px solid rgba(0,0,0,.12); }}
  .count-card b {{ font-size: 24px; display: block; }}
  .filters {{ margin: 12px 0; font-family: Arial, sans-serif; }}
  .filters button {{ font: inherit; font-size: 13px; margin-right: 6px; padding: 5px 12px; border-radius: 16px;
                     border: 1px solid #999; background: #fff; cursor: pointer; }}
  .filters button.active {{ background: #1d232b; color: #fff; border-color: #1d232b; }}
  .finding {{ background: #fff; border: 1px solid #d7d2c6; border-left-width: 6px; border-radius: 6px;
              padding: 14px 16px; margin: 12px 0; font-family: Arial, sans-serif; font-size: 14px; }}
  .finding h3 {{ margin: 0 0 6px; font-size: 15px; }}
  .finding .kv {{ margin: 4px 0; }}
  .finding .kv b {{ display: inline-block; min-width: 150px; }}
  .vals {{ margin: 8px 0; }}
  .vals table {{ font-size: 13px; }}
  pre.math {{ background: #f4f6f8; border: 1px solid #d3dae3; border-radius: 5px; padding: 10px 12px;
              font-size: 12.5px; overflow-x: auto; white-space: pre-wrap; }}
  details {{ margin: 8px 0; font-family: Arial, sans-serif; font-size: 14px; }}
  ul.plain {{ font-family: Arial, sans-serif; font-size: 14px; }}
  .ok {{ color: #14652d; }}
  .toolbar {{ position: sticky; top: 0; background: #f5f4f0ee; padding: 8px 0; z-index: 5;
              font-family: Arial, sans-serif; }}
  .toolbar button {{ font-size: 13px; padding: 6px 14px; cursor: pointer; }}
  @media print {{ .filters, .toolbar {{ display: none; }} body {{ background: #fff; }} }}
</style></head><body><div class="wrap">""")

    if embedded_note:
        A(f'<div class="toolbar">{embedded_note}</div>')

    A(f"""<header class="rpt">
<h1>Loan Docs Continuity Audit — {e(deal.get('name', ''))}</h1>
<div class="meta">Prepared {e(result['generated'])} &nbsp;|&nbsp; Ruleset: loan-docs-continuity-review
 (see rules/ruleset.md) &nbsp;|&nbsp; Internal use only</div>
</header>
<div class="disclaimer"><b>Scope:</b> {e(result['disclaimer'])}</div>""")

    # unreadable-document banner — top of report so it is never missed
    if result["review_flags"]:
        items = "".join(
            f"<li><b>{e(r['file'])}</b> ({e(r['type'])}): {e(r['note'])}</li>"
            for r in result["review_flags"])
        A(f'<div class="banner review"><b>&#9888; NEEDS MANUAL REVIEW — {len(result["review_flags"])} '
          f'document(s) could not be read.</b> Nothing below covers these files.<ul>{items}</ul></div>')

    if result["unconfirmed_count"]:
        A(f'<div class="banner warn"><b>Extraction not fully confirmed:</b> '
          f'{result["unconfirmed_count"]} of {result["usable_field_count"]} extracted data points have '
          f'not been human-confirmed in the review step. Findings based on unconfirmed values should be '
          f're-checked against the source documents.</div>')

    # ---- Executive summary ----
    A("<h2>Executive Summary</h2>")
    A('<table><tbody>')
    for lbl, key in (("Property", "Property address"), ("Sale price", "Sale price"),
                     ("Loan amount", "Loan amount (numerals)"), ("Interest rate", "Interest rate"),
                     ("Term (months)", "Term (months)"), ("Monthly payment (P&I)", "Monthly payment (P&I)"),
                     ("Closing date", "Closing date")):
        A(f"<tr><th style='width:220px'>{e(lbl)}</th><td>{e(snap(key))}</td></tr>")
    A("</tbody></table>")

    A('<div class="counts">')
    for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        fg, bg = SEV_COLORS[sev]
        A(f'<div class="count-card" style="background:{bg}"><b style="color:{fg}">{counts[sev]}</b>'
          f'<span style="color:{fg};font-weight:600">{sev}</span>'
          f'<div class="small">{e(SEV_MEANING[sev])}</div></div>')
    A(f'<div class="count-card"><b>{len(result["review_flags"]) + len(result["gaps"])}</b>'
      f'<span style="font-weight:600">NEEDS REVIEW</span>'
      f'<div class="small">Unreadable docs + data gaps</div></div>')
    A("</div>")

    # ---- Deal snapshot ----
    A("<h2>Deal Snapshot</h2><table><thead><tr><th>Data point</th><th>Value</th>"
      "<th>Source</th><th>Status</th></tr></thead><tbody>")
    for r in result["snapshot"]:
        A(f"<tr><td>{e(r['label'])}</td><td>{e(r['value'])}</td>"
          f"<td>{e(_src(r['doc'], r['page']))}</td><td>{e(r['status'])}</td></tr>")
    A("</tbody></table>")

    # ---- Findings ----
    A(f"<h2>Findings ({len(findings)}) — sorted CRITICAL first</h2>")
    if findings:
        A('<div class="filters" id="sev-filters"><button class="active" data-sev="ALL">All</button>')
        for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
            if counts[sev]:
                A(f'<button data-sev="{sev}">{sev} ({counts[sev]})</button>')
        A("</div>")
        for i, f in enumerate(findings, 1):
            fg, bg = SEV_COLORS[f["severity"]]
            A(f'<div class="finding" data-sev="{f["severity"]}" style="border-left-color:{fg}">')
            A(f'<h3><span class="sev" style="color:{fg};background:{bg}">{f["severity"]}</span> '
              f'&nbsp;#{i} — {e(f["issue"])}</h3>')
            A(f'<div class="kv"><b>Category:</b> {e(f["category"])} &nbsp;&nbsp; '
              f'<b>Rule:</b> {e(f["rule_id"])} — {e(f["rule_title"])} '
              f'<span class="small">(rules/ruleset.md)</span></div>')
            if f["details"]:
                A('<div class="vals"><table><thead><tr><th></th><th>Value</th><th>Source (document, page)</th>'
                  '</tr></thead><tbody>')
                for d in f["details"]:
                    A(f"<tr><td>{e(d.get('label') or '')}</td><td>{e(d['value'])}</td>"
                      f"<td>{e(_src(d['doc'], d['page']))}</td></tr>")
                A("</tbody></table></div>")
            if f.get("math"):
                A(f'<pre class="math">{e(f["math"])}</pre>')
            A(f'<div class="kv"><b>Impact:</b> {e(f["impact"])}</div>')
            A(f'<div class="kv"><b>Recommended action:</b> {e(f["action"])}</div>')
            A("</div>")
    else:
        A('<p class="ok" style="font-family:Arial,sans-serif">No findings — all checks that could run '
          'came back consistent. See "Verified" and "Data gaps" below for coverage.</p>')

    # ---- Occupancy cross-check ----
    A("<h2>Occupancy Cross-Check</h2>")
    if result["occupancy_table"]:
        A("<table><thead><tr><th>Document</th><th>Stated designation</th><th>Reads as</th>"
          "<th>Source</th></tr></thead><tbody>")
        for r in result["occupancy_table"]:
            A(f"<tr><td>{e(r['doc'])}</td><td>{e(r['value'])}</td><td>{e(r['normalized'])}</td>"
              f"<td>{e(_src(r['doc'], r['page']))}</td></tr>")
        A("</tbody></table>")
    else:
        A('<p class="small">No occupancy designations extracted — confirm manually.</p>')

    # ---- Verified checks ----
    A(f"<h2>Verified Consistent ({len(result['verified'])})</h2>")
    if result["verified"]:
        for v in result["verified"]:
            A(f'<details><summary class="ok">&#10003; [{e(v["rule_id"])}] {e(v["note"])}</summary>')
            if v.get("math"):
                A(f'<pre class="math">{e(v["math"])}</pre>')
            A("</details>")
    else:
        A('<p class="small">No checks completed cleanly — see findings and data gaps.</p>')

    # ---- Data gaps ----
    if result["gaps"]:
        A(f"<h2>Data Gaps — Needs Manual Review ({len(result['gaps'])})</h2>")
        A("<table><thead><tr><th>Document</th><th>Data point</th><th>Note</th></tr></thead><tbody>")
        for g in result["gaps"]:
            A(f"<tr><td>{e(g['doc'])}</td><td>{e(g['field'])}</td><td>{e(g['note'])}</td></tr>")
        A("</tbody></table>")

    # ---- Document inventory ----
    A("<h2>Documents Reviewed</h2>")
    A("<table><thead><tr><th>File</th><th>Classified as</th><th>Pages</th><th>Readable</th>"
      "<th>Classification confidence</th></tr></thead><tbody>")
    for d in result["documents"]:
        cls = d.get("classification") or {}
        readable = "yes" if d["readable"] else "NO — needs manual review"
        A(f"<tr><td>{e(d['file'])}</td><td>{e(d['type'])}</td><td>{e(d['pages'] or '')}</td>"
          f"<td>{e(readable)}</td><td>{e(cls.get('confidence', ''))} "
          f"<span class='small'>{e(cls.get('evidence', ''))}</span></td></tr>")
    A("</tbody></table>")
    if result["missing_docs"]:
        A('<p class="small"><b>Expected document types missing from this package:</b> '
          + e(", ".join(result["missing_docs"])) + "</p>")
        if result["core_missing_docs"]:
            A('<p class="small" style="color:#8f1616"><b>Core instruments missing:</b> '
              + e(", ".join(result["core_missing_docs"]))
              + " — checks involving them could not run.</p>")

    # ---- Follow-ups ----
    fu = result["followups"]
    A("<h2>Recommended Follow-Up Actions</h2>")
    for title, key in (("Critical corrections (immediate)", "critical"),
                       ("High-priority reconciliations", "high"),
                       ("Documentation requirements", "documentation"),
                       ("Administrative items", "administrative")):
        A(f"<h3 style='font-family:Arial,sans-serif;font-size:15px;margin:16px 0 6px'>{e(title)}</h3>")
        if fu[key]:
            A('<ul class="plain">')
            for item in fu[key]:
                A(f"<li>{e(item)}</li>")
            A("</ul>")
        else:
            A('<p class="small">None.</p>')

    A(f'<div class="disclaimer" style="margin-top:30px">{e(result["disclaimer"])}</div>')

    A("""<script>
(function () {
  var wrap = document.getElementById('sev-filters');
  if (!wrap) return;
  wrap.addEventListener('click', function (ev) {
    var btn = ev.target.closest('button'); if (!btn) return;
    wrap.querySelectorAll('button').forEach(function (b) { b.classList.remove('active'); });
    btn.classList.add('active');
    var sev = btn.getAttribute('data-sev');
    document.querySelectorAll('.finding').forEach(function (el) {
      el.style.display = (sev === 'ALL' || el.getAttribute('data-sev') === sev) ? '' : 'none';
    });
  });
})();
</script></div></body></html>""")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Markdown export
# ---------------------------------------------------------------------------

def render_markdown(result: dict) -> str:
    deal = result.get("deal", {})
    counts = result["counts"]
    L: list[str] = []
    A = L.append
    A(f"# Loan Docs Continuity Audit — {deal.get('name', '')}")
    A(f"\nPrepared {result['generated']} | Ruleset: loan-docs-continuity-review | Internal use only\n")
    A(f"> {result['disclaimer']}\n")

    if result["review_flags"]:
        A(f"## ⚠ NEEDS MANUAL REVIEW — {len(result['review_flags'])} unreadable document(s)\n")
        for r in result["review_flags"]:
            A(f"- **{r['file']}** ({r['type']}): {r['note']}")
        A("")
    if result["unconfirmed_count"]:
        A(f"> **Caution:** {result['unconfirmed_count']} of {result['usable_field_count']} extracted "
          f"data points are not human-confirmed.\n")

    A("## Executive Summary\n")
    A(f"Findings: **{counts['CRITICAL']} CRITICAL / {counts['HIGH']} HIGH / "
      f"{counts['MEDIUM']} MEDIUM / {counts['LOW']} LOW**; "
      f"{len(result['review_flags']) + len(result['gaps'])} items need manual review.\n")

    A("## Deal Snapshot\n")
    A("| Data point | Value | Source | Status |")
    A("|---|---|---|---|")
    for r in result["snapshot"]:
        A(f"| {r['label']} | {r['value']} | {_src(r['doc'], r['page'])} | {r['status']} |")
    A("")

    A(f"## Findings ({len(result['findings'])}) — CRITICAL first\n")
    for i, f in enumerate(result["findings"], 1):
        A(f"### #{i} [{f['severity']}] {f['issue']}\n")
        A(f"- **Category:** {f['category']}  |  **Rule:** {f['rule_id']} — {f['rule_title']}")
        for d in f["details"]:
            lbl = f"{d['label']}: " if d.get("label") else ""
            A(f"- {lbl}`{d['value']}` — {_src(d['doc'], d['page'])}")
        if f.get("math"):
            A("\n```\n" + f["math"] + "\n```")
        A(f"- **Impact:** {f['impact']}")
        A(f"- **Recommended action:** {f['action']}\n")

    A("## Occupancy Cross-Check\n")
    if result["occupancy_table"]:
        A("| Document | Stated | Reads as | Source |")
        A("|---|---|---|---|")
        for r in result["occupancy_table"]:
            A(f"| {r['doc']} | {r['value']} | {r['normalized']} | {_src(r['doc'], r['page'])} |")
    else:
        A("No occupancy designations extracted — confirm manually.")
    A("")

    A(f"## Verified Consistent ({len(result['verified'])})\n")
    for v in result["verified"]:
        A(f"- ✓ [{v['rule_id']}] {v['note']}")
        if v.get("math"):
            A("\n```\n" + v["math"] + "\n```")
    A("")

    if result["gaps"]:
        A(f"## Data Gaps — Needs Manual Review ({len(result['gaps'])})\n")
        for g in result["gaps"]:
            A(f"- {g['doc']} — {g['field']}: {g['note']}")
        A("")

    A("## Documents Reviewed\n")
    A("| File | Classified as | Pages | Readable |")
    A("|---|---|---|---|")
    for d in result["documents"]:
        A(f"| {d['file']} | {d['type']} | {d['pages'] or ''} | "
          f"{'yes' if d['readable'] else 'NO — manual review'} |")
    if result["missing_docs"]:
        A(f"\n**Expected document types missing:** {', '.join(result['missing_docs'])}")
    A("")

    fu = result["followups"]
    A("## Recommended Follow-Up Actions\n")
    for title, key in (("Critical corrections (immediate)", "critical"),
                       ("High-priority reconciliations", "high"),
                       ("Documentation requirements", "documentation"),
                       ("Administrative items", "administrative")):
        A(f"### {title}\n")
        if fu[key]:
            for item in fu[key]:
                A(f"- {item}")
        else:
            A("- None.")
        A("")

    A(f"---\n*{result['disclaimer']}*")
    return "\n".join(L)
