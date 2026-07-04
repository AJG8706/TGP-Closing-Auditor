"""Findings Board — interactive, color-coded triage view of an audit result.

Self-contained HTML (no external resources) rendered from the same engine
result as the report. Visual encoding rules:
  * Severity is a status color and NEVER color-alone — every chip pairs an
    icon glyph + text label, and cards carry a severity stripe + chip.
  * The five finding categories get identity dots from a CVD-validated
    categorical palette (blue/aqua/yellow/green/violet — red and orange are
    excluded so no category impersonates a severity).
  * Counts use tabular numerals; filters are toggles that combine
    (severity ∩ category ∩ search); group-by re-sections the cards.
"""

from __future__ import annotations

import html as _html
import json

SEV = {
    "CRITICAL": {"ink": "#8f1616", "fill": "#fdecec", "stripe": "#b3261e", "icon": "&#10006;",
                 "meaning": "Cannot close/purchase until resolved"},
    "HIGH":     {"ink": "#9a4d00", "fill": "#fff3e5", "stripe": "#d97706", "icon": "&#9650;",
                 "meaning": "Resolve before file completion"},
    "MEDIUM":   {"ink": "#7a6200", "fill": "#fdf7e0", "stripe": "#caa53d", "icon": "&#9670;",
                 "meaning": "Reconcile if time permits"},
    "LOW":      {"ink": "#3c4a5a", "fill": "#eef2f6", "stripe": "#8195aa", "icon": "&#9675;",
                 "meaning": "Informational"},
}
REVIEW = {"ink": "#7c5200", "fill": "#fff8ed", "stripe": "#e0a63c", "icon": "?",
          "meaning": "Unreadable documents + data gaps — verify by hand"}

# categorical identity dots (validated order; labels always accompany the dot)
CAT = {
    "Property": "#2a78d6",
    "Amounts": "#1baf7a",
    "Parties": "#eda100",
    "Dates": "#008300",
    "Compliance": "#4a3aa7",
    "Documentation": "#52514e",
}

TIER_LABEL = {
    1: "Priority 1 — Property descriptions",
    2: "Priority 2 — Dollar amounts",
    3: "Priority 3 — Party names",
    4: "Priority 4 — Dates",
    5: "Additional checks",
    0: "Documentation",
}


def e(s) -> str:
    return _html.escape(str(s if s is not None else ""))


def _src(d) -> str:
    if not d.get("doc"):
        return ""
    p = f", p.{d['page']}" if d.get("page") else ""
    return f"{d['doc']}{p}"


def render_board(result: dict, embedded_note: str = "") -> str:
    deal = result.get("deal", {})
    counts = result["counts"]
    findings = result["findings"]
    review_n = len(result["review_flags"]) + len(result["gaps"])

    from . import rules as _rules

    cards = []
    for i, f in enumerate(findings, 1):
        sv = SEV[f["severity"]]
        cat_dot = CAT.get(f["category"], "#52514e")
        tier = _rules.RULES[f["rule_id"]]["tier"]
        vals = ""
        if f["details"]:
            rows = "".join(
                f"<tr><td class='vlabel'>{e(d.get('label') or '')}</td>"
                f"<td class='vval'>{e(d['value'])}</td>"
                f"<td class='vsrc'>{e(_src(d))}</td></tr>"
                for d in f["details"])
            vals = (f"<table class='vals'><thead><tr><th></th><th>Value</th>"
                    f"<th>Source (document, page)</th></tr></thead><tbody>{rows}</tbody></table>")
        math = f"<pre class='math'>{e(f['math'])}</pre>" if f.get("math") else ""
        search_blob = e(" ".join([
            f["issue"], f["category"], f["rule_id"], f["severity"],
            " ".join(d["value"] for d in f["details"]),
        ]).lower())
        cards.append(f"""
<article class="card" data-sev="{f['severity']}" data-cat="{e(f['category'])}" data-tier="{tier}"
         data-search="{search_blob}" style="--stripe:{sv['stripe']}">
  <header>
    <span class="chip" style="color:{sv['ink']};background:{sv['fill']}">
      <span aria-hidden="true">{sv['icon']}</span> {f['severity']}</span>
    <span class="cat"><span class="dot" style="background:{cat_dot}" aria-hidden="true"></span>
      {e(f['category'])}</span>
    <span class="rule">{e(f['rule_id'])}</span>
    <span class="n">#{i}</span>
  </header>
  <h3>{e(f['issue'])}</h3>
  {vals}
  <details>
    <summary>Why it matters &amp; recommended action</summary>
    <p><b>Impact:</b> {e(f['impact'])}</p>
    <p><b>Recommended action:</b> {e(f['action'])}</p>
    <p class="rulenote">Rule {e(f['rule_id'])} — {e(f['rule_title'])} (rules/ruleset.md)</p>
    {math}
  </details>
</article>""")

    review_cards = []
    for r in result["review_flags"]:
        review_cards.append(f"""
<article class="card review" data-sev="REVIEW" data-cat="Documentation" data-tier="0"
         data-search="{e((r['file'] + ' ' + r['note']).lower())}" style="--stripe:{REVIEW['stripe']}">
  <header><span class="chip" style="color:{REVIEW['ink']};background:{REVIEW['fill']}">
    <span aria-hidden="true">?</span> NEEDS REVIEW</span>
    <span class="cat"><span class="dot" style="background:{CAT['Documentation']}" aria-hidden="true"></span>
    Documentation</span><span class="rule">D-1</span></header>
  <h3>Unreadable document: {e(r['file'])} ({e(r['type'])})</h3>
  <p class="gapnote">{e(r['note'])}</p>
</article>""")
    for g in result["gaps"]:
        review_cards.append(f"""
<article class="card review" data-sev="REVIEW" data-cat="Documentation" data-tier="0"
         data-search="{e((g['doc'] + ' ' + g['field'] + ' ' + g['note']).lower())}" style="--stripe:{REVIEW['stripe']}">
  <header><span class="chip" style="color:{REVIEW['ink']};background:{REVIEW['fill']}">
    <span aria-hidden="true">?</span> NEEDS REVIEW</span>
    <span class="cat"><span class="dot" style="background:{CAT['Documentation']}" aria-hidden="true"></span>
    Documentation</span><span class="rule">{e(g['rule_id'])}</span></header>
  <h3>{e(g['doc'])} — {e(g['field'])}</h3>
  <p class="gapnote">{e(g['note'])}</p>
</article>""")

    tiles = []
    for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        sv = SEV[sev]
        tiles.append(f"""
<button class="tile" data-filter-sev="{sev}" aria-pressed="true"
        style="--ink:{sv['ink']};--fill:{sv['fill']};--stripe:{sv['stripe']}">
  <span class="count">{counts[sev]}</span>
  <span class="lab"><span aria-hidden="true">{sv['icon']}</span> {sev}</span>
  <span class="meaning">{sv['meaning']}</span>
</button>""")
    tiles.append(f"""
<button class="tile" data-filter-sev="REVIEW" aria-pressed="true"
        style="--ink:{REVIEW['ink']};--fill:{REVIEW['fill']};--stripe:{REVIEW['stripe']}">
  <span class="count">{review_n}</span>
  <span class="lab"><span aria-hidden="true">?</span> NEEDS REVIEW</span>
  <span class="meaning">{REVIEW['meaning']}</span>
</button>""")

    cats_present = sorted({f["category"] for f in findings} | ({"Documentation"} if review_cards else set()))
    cat_chips = "".join(
        f"""<button class="catchip" data-filter-cat="{e(c)}" aria-pressed="true">
<span class="dot" style="background:{CAT.get(c, '#52514e')}" aria-hidden="true"></span>{e(c)}</button>"""
        for c in cats_present)

    tier_labels_js = json.dumps({str(k): v for k, v in TIER_LABEL.items()})
    sev_meanings_js = json.dumps({k: v["meaning"] for k, v in SEV.items()} | {"REVIEW": REVIEW["meaning"]})

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Findings Board — {e(deal.get('name', ''))}</title>
<style>
  :root {{
    color-scheme: light;
    --paper: #f5f4f0; --card: #ffffff; --ink: #1d232b; --muted: #5a6472;
    --line: #d7d2c6;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--paper); color: var(--ink);
         font-family: 'Helvetica Neue', Arial, sans-serif; }}
  .wrap {{ max-width: 1080px; margin: 0 auto; padding: 22px 20px 70px; }}
  .masthead {{ border-bottom: 3px double var(--ink); padding-bottom: 12px; margin-bottom: 16px; }}
  .masthead h1 {{ font-family: Georgia, 'Times New Roman', serif; font-size: 24px; margin: 0 0 4px;
                  text-wrap: balance; }}
  .masthead .meta {{ font-size: 12.5px; color: var(--muted); }}
  .scopechip {{ display: inline-block; margin-top: 8px; font-size: 12px; color: var(--muted);
                border: 1px solid var(--line); border-radius: 12px; padding: 2px 10px; background: var(--card); }}

  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 10px; margin: 16px 0 12px; }}
  .tile {{ text-align: left; font: inherit; cursor: pointer; border: 1px solid var(--line);
           border-top: 4px solid var(--stripe); border-radius: 8px; background: var(--fill);
           color: var(--ink); padding: 10px 12px; display: flex; flex-direction: column; gap: 2px; }}
  .tile .count {{ font-size: 30px; font-weight: 700; color: var(--ink);
                  font-variant-numeric: tabular-nums; line-height: 1.05; }}
  .tile .lab {{ font-weight: 700; font-size: 12px; letter-spacing: .4px; color: var(--ink); }}
  .tile .meaning {{ font-size: 11.5px; color: var(--muted); }}
  .tile[aria-pressed="false"] {{ background: var(--card); opacity: .45; border-top-color: var(--line); }}
  .tile:focus-visible, .catchip:focus-visible, .card :focus-visible {{
    outline: 2px solid #1c4c9c; outline-offset: 2px; }}

  .controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0 18px; }}
  .catchip {{ font: inherit; font-size: 12.5px; cursor: pointer; display: inline-flex; align-items: center;
              gap: 6px; border: 1px solid var(--line); border-radius: 14px; background: var(--card);
              padding: 4px 11px; color: var(--ink); }}
  .catchip[aria-pressed="false"] {{ opacity: .4; }}
  .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; flex: none; }}
  .controls input[type=search] {{ font: inherit; font-size: 13px; padding: 6px 10px;
    border: 1px solid var(--line); border-radius: 6px; min-width: 210px; background: var(--card); }}
  .controls label {{ font-size: 12.5px; color: var(--muted); margin-left: auto; }}
  .controls select {{ font: inherit; font-size: 13px; padding: 5px 8px; border: 1px solid var(--line);
                      border-radius: 6px; background: var(--card); }}

  .grouphead {{ font-family: Georgia, serif; font-size: 16px; margin: 22px 0 8px;
                border-bottom: 1px solid var(--line); padding-bottom: 4px; }}
  .grouphead .gcount {{ color: var(--muted); font-family: Arial, sans-serif; font-size: 12.5px; }}

  .card {{ background: var(--card); border: 1px solid var(--line); border-left: 6px solid var(--stripe);
           border-radius: 8px; padding: 12px 16px; margin: 10px 0; }}
  .card header {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .chip {{ display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 700;
           letter-spacing: .4px; border-radius: 4px; padding: 2px 9px; }}
  .cat {{ display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--muted); }}
  .rule {{ font-family: ui-monospace, 'Courier New', monospace; font-size: 12px; color: var(--muted); }}
  .card .n {{ margin-left: auto; font-size: 12px; color: var(--muted);
              font-variant-numeric: tabular-nums; }}
  .card h3 {{ font-family: Georgia, serif; font-size: 15.5px; margin: 8px 0 6px; font-weight: 600;
              text-wrap: balance; }}
  table.vals {{ border-collapse: collapse; width: 100%; font-size: 12.8px; margin: 6px 0; }}
  table.vals th, table.vals td {{ border: 1px solid #e4e0d6; padding: 5px 8px; text-align: left;
                                  vertical-align: top; }}
  table.vals th {{ background: #f1efe9; font-weight: 600; font-size: 11.5px; }}
  td.vlabel {{ color: var(--muted); width: 190px; }}
  td.vval {{ font-weight: 600; }}
  td.vsrc {{ color: var(--muted); }}
  details {{ margin-top: 6px; font-size: 13px; }}
  summary {{ cursor: pointer; color: #1c4c9c; font-size: 12.5px; }}
  details p {{ margin: 6px 0; }}
  .rulenote {{ color: var(--muted); font-size: 12px; }}
  pre.math {{ background: #f4f6f8; border: 1px solid #d3dae3; border-radius: 5px; padding: 9px 11px;
              font-size: 12px; white-space: pre-wrap; overflow-x: auto; }}
  .gapnote {{ font-size: 13px; color: var(--muted); margin: 6px 0 0; }}
  .empty {{ text-align: center; color: var(--muted); padding: 40px 0; font-size: 14px; display: none; }}
  .foot {{ margin-top: 28px; font-size: 12.5px; color: var(--muted); border-top: 1px solid var(--line);
           padding-top: 10px; }}
  .toolbar {{ position: sticky; top: 0; background: #f5f4f0ee; padding: 8px 0; z-index: 5; }}
  @media print {{ .controls, .toolbar {{ display: none; }} }}
</style></head><body><div class="wrap">
{f'<div class="toolbar">{embedded_note}</div>' if embedded_note else ''}
<header class="masthead">
  <h1>Findings Board — {e(deal.get('name', ''))}</h1>
  <div class="meta">Prepared {e(result['generated'])} &nbsp;|&nbsp; Ruleset: loan-docs-continuity-review
   &nbsp;|&nbsp; Internal use only</div>
  <span class="scopechip">Factual continuity check — not legal advice. Verify every finding against
  the source documents.</span>
</header>

<div class="tiles" role="group" aria-label="Filter by severity">{''.join(tiles)}</div>

<div class="controls">
  {cat_chips}
  <input type="search" id="q" placeholder="Search findings, values, rules&hellip;"
         aria-label="Search findings">
  <label>Group by
    <select id="groupby">
      <option value="sev" selected>Severity</option>
      <option value="cat">Category</option>
      <option value="tier">Priority tier</option>
    </select></label>
</div>

<main id="cards">{''.join(cards)}{''.join(review_cards)}</main>
<p class="empty" id="empty">No findings match the current filters.</p>

<p class="foot">{len(result['verified'])} check(s) verified consistent (see the full report for the
math). {e(result['disclaimer'])}</p>
</div>
<script>
(function () {{
  var TIERS = {tier_labels_js};
  var MEANING = {sev_meanings_js};
  var SEVORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "REVIEW"];
  var main = document.getElementById('cards');
  var cards = Array.prototype.slice.call(main.querySelectorAll('.card'));
  var state = {{ sev: new Set(SEVORDER), cat: null, q: '', group: 'sev' }};
  state.cat = new Set(cards.map(function (c) {{ return c.dataset.cat; }}));

  function keyFor(c) {{
    if (state.group === 'sev') return c.dataset.sev;
    if (state.group === 'cat') return c.dataset.cat;
    return c.dataset.tier;
  }}
  function headFor(k) {{
    if (state.group === 'sev') return k + (MEANING[k] ? ' — ' + MEANING[k] : '');
    if (state.group === 'cat') return k;
    return TIERS[k] || k;
  }}
  function orderFor(k) {{
    if (state.group === 'sev') return SEVORDER.indexOf(k);
    if (state.group === 'tier') return k === '0' ? 99 : parseInt(k, 10);
    return k;
  }}
  function visible(c) {{
    if (!state.sev.has(c.dataset.sev)) return false;
    if (!state.cat.has(c.dataset.cat)) return false;
    if (state.q && c.dataset.search.indexOf(state.q) === -1) return false;
    return true;
  }}
  function render() {{
    main.innerHTML = '';
    var groups = {{}};
    cards.forEach(function (c) {{
      if (!visible(c)) return;
      var k = keyFor(c);
      (groups[k] = groups[k] || []).push(c);
    }});
    var keys = Object.keys(groups).sort(function (a, b) {{
      var oa = orderFor(a), ob = orderFor(b);
      return oa < ob ? -1 : oa > ob ? 1 : 0;
    }});
    var shown = 0;
    keys.forEach(function (k) {{
      var h = document.createElement('h2');
      h.className = 'grouphead';
      h.innerHTML = headFor(k) + ' <span class="gcount">(' + groups[k].length + ')</span>';
      main.appendChild(h);
      groups[k].forEach(function (c) {{ main.appendChild(c); shown++; }});
    }});
    document.getElementById('empty').style.display = shown ? 'none' : 'block';
  }}

  document.querySelectorAll('[data-filter-sev]').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var s = b.dataset.filterSev;
      var on = b.getAttribute('aria-pressed') === 'true';
      b.setAttribute('aria-pressed', on ? 'false' : 'true');
      if (on) state.sev.delete(s); else state.sev.add(s);
      render();
    }});
  }});
  document.querySelectorAll('[data-filter-cat]').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var s = b.dataset.filterCat;
      var on = b.getAttribute('aria-pressed') === 'true';
      b.setAttribute('aria-pressed', on ? 'false' : 'true');
      if (on) state.cat.delete(s); else state.cat.add(s);
      render();
    }});
  }});
  document.getElementById('q').addEventListener('input', function (ev) {{
    state.q = ev.target.value.trim().toLowerCase(); render();
  }});
  document.getElementById('groupby').addEventListener('change', function (ev) {{
    state.group = ev.target.value; render();
  }});
  render();
}})();
</script></body></html>"""
