"""Flask web UI: package overview, extraction review/confirm, findings report.

Run with:  python -m auditor serve [--runs-dir runs] [--port 5000]

The review screen is the heart of the "assisted extraction" requirement:
every extracted value is shown next to its source (document, page, quote) and
must be confirmed or corrected before the report counts it as reviewed. The
report runs live off package.json every time it is requested.
"""

from __future__ import annotations

import io
import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from flask import (Flask, Response, abort, redirect, render_template_string,
                   request, url_for)

from . import board, engine, monday_push, report, schema

# A run name maps 1:1 to a directory under runs/ and is interpolated into URLs
# and generated HTML. Restrict it to a filesystem- and HTML-safe charset so a
# name can never carry path-traversal sequences or HTML/JS metacharacters.
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,120}$")


def valid_name(name: str) -> bool:
    return bool(NAME_RE.match(name)) and name not in (".", "..")

BASE = """
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} — TGP Closing Auditor</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: 'Helvetica Neue', Arial, sans-serif; margin: 0; background: #f2f3f5; color: #1d232b; }
  nav { background: #1d232b; color: #fff; padding: 10px 22px; font-size: 15px; }
  nav a { color: #ffd98a; text-decoration: none; margin-right: 18px; }
  .wrap { max-width: 1100px; margin: 0 auto; padding: 22px 20px 60px; }
  h1 { font-size: 22px; } h2 { font-size: 17px; margin-top: 28px; }
  table { border-collapse: collapse; width: 100%; background: #fff; font-size: 13.5px; }
  th, td { border: 1px solid #d8dbe0; padding: 7px 9px; text-align: left; vertical-align: top; }
  th { background: #e8eaee; }
  .btn { display: inline-block; background: #1d232b; color: #fff; border: 0; border-radius: 5px;
         padding: 8px 16px; font-size: 14px; cursor: pointer; text-decoration: none; }
  .btn.secondary { background: #5a6472; }
  .btn.warn { background: #9a4d00; }
  .pill { display: inline-block; border-radius: 10px; padding: 1px 9px; font-size: 12px; font-weight: 600; }
  .pill.extracted { background: #fdf7e0; color: #8a6d00; }
  .pill.confirmed { background: #e3f3e6; color: #14652d; }
  .pill.corrected { background: #e3ecfb; color: #1c4c9c; }
  .pill.not_found { background: #fdecec; color: #8f1616; }
  .quote { color: #667; font-size: 12px; max-width: 420px; white-space: pre-wrap; }
  input[type=text], select { width: 100%; font: inherit; padding: 5px 7px; border: 1px solid #b9bfc8;
    border-radius: 4px; }
  input.pg { width: 64px; }
  .note { background: #eef1f5; border: 1px solid #c6cedb; border-radius: 6px; padding: 10px 14px;
          font-size: 13px; margin: 12px 0; }
  .flash { background: #e3f3e6; border: 1px solid #2f8a4b; border-radius: 6px; padding: 10px 14px; margin: 12px 0; }
  .error { background: #fdecec; border: 1px solid #b3261e; border-radius: 6px; padding: 10px 14px; margin: 12px 0; }
  .docblock { background: #fff; border: 1px solid #d8dbe0; border-radius: 8px; padding: 14px 16px; margin: 16px 0; }
  .docblock h3 { margin: 0 0 8px; font-size: 15px; }
  .muted { color: #667; font-size: 12.5px; }
</style></head><body>
<nav><a href="{{ url_for('index') }}">&#8962; Packages</a>
{% if run %}<a href="{{ url_for('overview', name=run) }}">{{ run }}</a>
<a href="{{ url_for('review', name=run) }}">Review extraction</a>
<a href="{{ url_for('board_view', name=run) }}">Findings board</a>
<a href="{{ url_for('report_view', name=run) }}">Report</a>{% endif %}
<span style="float:right;font-size:12px;color:#aab">Factual continuity check — not legal advice</span></nav>
<div class="wrap">{% if flash %}<div class="flash">{{ flash }}</div>{% endif %}
{% if error %}<div class="error">{{ error }}</div>{% endif %}
{{ body }}</div></body></html>
"""

INDEX_BODY = """
<h1>Closing packages</h1>
<p class="note">One Drive folder = one closing package = one audit run. Packages live under
<code>{{ runs_dir }}</code>. To create one from a Drive folder, run the <b>drive-audit</b> skill in
Claude Code (see README) — it lists the folder, reads each PDF, classifies and extracts, and
creates the package here for review.</p>
{% if runs %}
<table><thead><tr><th>Package</th><th>Documents</th><th>Fields (confirmed/total)</th><th></th></tr></thead><tbody>
{% for r in runs %}
<tr><td><b>{{ r.name }}</b><div class="muted">{{ r.folder }}</div></td>
<td>{{ r.docs }}</td><td>{{ r.confirmed }}/{{ r.fields }}</td>
<td><a class="btn" href="{{ url_for('overview', name=r.name) }}">Open</a></td></tr>
{% endfor %}</tbody></table>
{% else %}<p>No packages yet.</p>{% endif %}
"""

OVERVIEW_BODY = """
<h1>{{ deal.name }}</h1>
<p class="muted">{{ deal.drive_folder_url or deal.drive_folder_id or '' }}</p>
<p>
<a class="btn" href="{{ url_for('review', name=run) }}">1&#41; Review &amp; confirm extraction</a>
<a class="btn secondary" href="{{ url_for('board_view', name=run) }}">2&#41; Findings board</a>
<a class="btn secondary" href="{{ url_for('report_view', name=run) }}">3&#41; Full report</a>
</p>
{% if unconfirmed %}<div class="note"><b>{{ unconfirmed }}</b> extracted field(s) not yet confirmed —
do the review step before treating the report as final.</div>{% endif %}
<h2>Documents in this package</h2>
<table><thead><tr><th>File</th><th>Classified as</th><th>Pages</th><th>Readable</th><th>Classification</th></tr></thead>
<tbody>{% for d in docs %}
<tr><td>{{ d.file_name }}</td><td>{{ d.type_label }}</td><td>{{ d.pages or '' }}</td>
<td>{% if d.readable %}yes{% else %}<b style="color:#8f1616">NO — needs manual review</b>{% endif %}</td>
<td class="muted">{{ d.classification.confidence }} — {{ d.classification.evidence }}</td></tr>
{% endfor %}</tbody></table>
{% if missing %}<h2>Expected document types missing</h2><ul>
{% for m in missing %}<li>{{ m }}</li>{% endfor %}</ul>{% endif %}
"""

REVIEW_BODY = """
<h1>Review extraction — {{ deal.name }}</h1>
<p class="note">Check every value against its source quote (document + page shown beside it).
Fix anything wrong, set its status to <b>corrected</b> (or <b>confirmed</b> if right, <b>not found</b>
if the document doesn't state it), then save. The audit report flags any value left
un-confirmed. A wrong value silently driving a finding is the worst outcome — this screen is
what prevents it.</p>
<form method="post">
{% for block in blocks %}
<div class="docblock">
<h3>{{ block.doc_label }} <span class="muted">({{ block.file_name }})</span></h3>
{% if not block.readable %}<p style="color:#8f1616"><b>Unreadable document</b> — no fields extracted;
review the file manually.</p>{% endif %}
<table><thead><tr><th style="width:220px">Data point</th><th style="width:260px">Extracted value</th>
<th style="width:70px">Page</th><th>Source quote</th><th style="width:120px">Status</th></tr></thead><tbody>
{% for f in block.fields %}
<tr>
<td>{{ f.label }}<div class="muted">{{ f.field }} · by {{ f.extracted_by }} · {{ f.confidence }}</div></td>
<td><input type="text" name="f_{{ f.idx }}_value" value="{{ f.value }}"></td>
<td><input class="pg" type="text" name="f_{{ f.idx }}_page" value="{{ f.page if f.page is not none else '' }}"></td>
<td class="quote">{{ f.quote }}</td>
<td><select name="f_{{ f.idx }}_status">
{% for s in statuses %}<option value="{{ s }}" {% if f.status == s %}selected{% endif %}>{{ s }}</option>{% endfor %}
</select></td>
</tr>
{% endfor %}
</tbody></table>
</div>
{% endfor %}
<p>
<button class="btn" type="submit" name="action" value="save">Save changes</button>
<button class="btn warn" type="submit" name="action" value="save_confirm"
 onclick="return confirm('Mark every field that still says extracted as confirmed? Only do this after actually checking each value.')">
Save + confirm all remaining</button>
<a class="btn secondary" href="{{ url_for('report_view', name=run) }}">Go to report</a>
</p>
</form>
<h2>Add a missing data point manually</h2>
<form method="post" action="{{ url_for('add_field', name=run) }}">
<table><tr>
<td><select name="doc_id">{% for b in blocks %}<option value="{{ b.doc_id }}">{{ b.doc_label }}</option>{% endfor %}</select></td>
<td><select name="field">{% for k, meta in catalog %}<option value="{{ k }}">{{ meta.label }}</option>{% endfor %}</select></td>
<td><input type="text" name="value" placeholder="Value"></td>
<td><input class="pg" type="text" name="page" placeholder="Page"></td>
<td><button class="btn" type="submit">Add (as corrected)</button></td>
</tr></table>
</form>
"""


def create_app(runs_dir: str | Path = "runs") -> Flask:
    app = Flask(__name__)
    runs_dir = Path(runs_dir)

    def _host_is_local(host: str) -> bool:
        """Accept only loopback hosts. Blocks DNS-rebinding: a foreign name
        (evil.com) rebound to 127.0.0.1 still arrives with Host: evil.com."""
        if not host:
            return False
        hostname = host.rsplit(":", 1)[0].strip("[]").lower()
        if hostname in ("localhost", "localhost.localdomain"):
            return True
        try:
            return ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            return False

    @app.before_request
    def _guard():
        # DNS-rebinding defense: the app serves borrower PII on loopback only.
        if not _host_is_local(request.host):
            abort(403, "This tool only serves loopback hosts.")
        # CSRF defense: state-changing requests must originate from this app.
        # The attacker's page can force the POST but cannot forge a same-origin
        # Origin/Referer, and cannot read one to replay it.
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("Origin")
            source = origin or request.headers.get("Referer")
            if not source:
                abort(403, "Missing Origin/Referer on a state-changing request.")
            src_host = urlsplit(source).netloc
            if src_host != request.host or not _host_is_local(src_host):
                abort(403, "Cross-origin state-changing request refused.")

    def _pkg_path(name: str) -> Path:
        if not valid_name(name):
            abort(404)
        p = (runs_dir / name).resolve()
        if runs_dir.resolve() not in p.parents:
            abort(404)
        if not (p / "package.json").exists():
            abort(404)
        return p

    def page(title, body_tpl, run=None, flash=None, error=None, **ctx):
        body = render_template_string(body_tpl, run=run, **ctx)
        return render_template_string(BASE, title=title, body=body, run=run,
                                      flash=flash, error=error)

    @app.route("/")
    def index():
        runs = []
        if runs_dir.is_dir():
            for d in sorted(runs_dir.iterdir()):
                if (d / "package.json").exists():
                    try:
                        pkg = schema.load_package(d)
                    except Exception:
                        continue
                    fields = [e for e in pkg.get("fields", []) if schema.usable(e)]
                    confirmed = [e for e in fields if e.get("status") in ("confirmed", "corrected")]
                    runs.append({
                        "name": d.name,
                        "folder": pkg["deal"].get("drive_folder_url", ""),
                        "docs": len(pkg.get("documents", [])),
                        "fields": len(fields),
                        "confirmed": len(confirmed),
                    })
        return page("Packages", INDEX_BODY, runs=runs, runs_dir=str(runs_dir))

    @app.route("/pkg/<name>")
    def overview(name):
        pkg = schema.load_package(_pkg_path(name))
        docs = []
        for d in pkg.get("documents", []):
            docs.append({**d, "type_label": schema.DOC_TYPES.get(
                d.get("type", "other"), schema.DOC_TYPES["other"])["label"],
                "classification": d.get("classification") or {}})
        missing = [schema.DOC_TYPES[t]["label"] for t in schema.missing_expected_types(pkg)]
        unconfirmed = len([e for e in pkg.get("fields", [])
                           if schema.usable(e) and e.get("status") == "extracted"])
        return page(name, OVERVIEW_BODY, run=name, deal=pkg["deal"], docs=docs,
                    missing=missing, unconfirmed=unconfirmed,
                    flash=request.args.get("flash"), error=request.args.get("error"))

    @app.route("/pkg/<name>/review", methods=["GET", "POST"])
    def review(name):
        path = _pkg_path(name)
        pkg = schema.load_package(path)
        flash = None
        if request.method == "POST":
            action = request.form.get("action", "save")
            changed = 0
            for idx, entry in enumerate(pkg.get("fields", [])):
                v = request.form.get(f"f_{idx}_value")
                if v is None:
                    continue
                pg = request.form.get(f"f_{idx}_page", "").strip()
                st = request.form.get(f"f_{idx}_status", entry.get("status", "extracted"))
                if v.strip() != str(entry.get("value", "")).strip():
                    entry["value"] = v.strip()
                    if st == "extracted":
                        st = "corrected"
                entry.setdefault("source", {})["page"] = int(pg) if pg.isdigit() else None
                if st in schema.FIELD_STATUSES:
                    entry["status"] = st
                changed += 1
            if action == "save_confirm":
                for entry in pkg.get("fields", []):
                    if schema.usable(entry) and entry.get("status") == "extracted":
                        entry["status"] = "confirmed"
            schema.save_package(pkg, path)
            flash = "Saved." + (" All remaining extracted fields marked confirmed." if action == "save_confirm" else "")

        blocks = []
        for d in pkg.get("documents", []):
            fields = []
            for idx, e in enumerate(pkg.get("fields", [])):
                if e.get("doc_id") != d["id"]:
                    continue
                src = e.get("source", {}) or {}
                fields.append({
                    "idx": idx, "field": e.get("field", ""), "label": e.get("label", e.get("field", "")),
                    "value": e.get("value", ""), "page": src.get("page"),
                    "quote": src.get("quote", ""), "status": e.get("status", "extracted"),
                    "confidence": e.get("confidence", ""), "extracted_by": e.get("extracted_by", ""),
                })
            blocks.append({
                "doc_id": d["id"], "file_name": d.get("file_name", ""),
                "doc_label": schema.doc_label(pkg, d["id"]),
                "readable": d.get("readable", True), "fields": fields,
            })
        return page(f"Review — {name}", REVIEW_BODY, run=name, deal=pkg["deal"],
                    blocks=blocks, statuses=schema.FIELD_STATUSES,
                    catalog=sorted(schema.FIELD_CATALOG.items()), flash=flash)

    @app.route("/pkg/<name>/add-field", methods=["POST"])
    def add_field(name):
        path = _pkg_path(name)
        pkg = schema.load_package(path)
        doc_id = request.form.get("doc_id", "")
        field = request.form.get("field", "")
        value = request.form.get("value", "").strip()
        pg = request.form.get("page", "").strip()
        if field in schema.FIELD_CATALOG and schema.doc_by_id(pkg, doc_id) and value:
            pkg.setdefault("fields", []).append({
                "id": f"{doc_id}.{field}",
                "field": field, "doc_id": doc_id,
                "label": schema.FIELD_CATALOG[field]["label"],
                "value": value,
                "source": {"doc_id": doc_id, "page": int(pg) if pg.isdigit() else None,
                           "quote": "(entered manually in review)"},
                "status": "corrected", "confidence": "high", "extracted_by": "manual",
            })
            schema.save_package(pkg, path)
        return redirect(url_for("review", name=name))

    def _toolbar(name, other_view=""):
        # name reaches here only after valid_name() in _pkg_path, so it is
        # already [A-Za-z0-9._-]; quote_plus is defense in depth for the URL
        # context since this string bypasses the report/board e() escaper.
        name = quote_plus(name)
        return (f'<a class="btn" style="background:#1d232b;color:#fff;padding:6px 14px;'
                f'border-radius:5px;text-decoration:none" href="/pkg/{name}/review">&#8592; Back to review</a> '
                f'{other_view}'
                f'&nbsp; <a style="margin-left:10px" href="/pkg/{name}/export">Export (HTML + Markdown '
                f'saved to the run folder)</a>'
                f'<form method="post" action="/pkg/{name}/monday" style="display:inline;margin-left:18px">'
                f'<button type="submit">Push summary to monday.com (optional)</button></form>')

    @app.route("/pkg/<name>/report")
    def report_view(name):
        pkg = schema.load_package(_pkg_path(name))
        result = engine.run_audit(pkg)
        link = (f'&nbsp; <a style="margin-left:10px" href="/pkg/{name}/board">'
                f'Findings board view</a>')
        return Response(report.render_html(result, embedded_note=_toolbar(name, link)),
                        mimetype="text/html")

    @app.route("/pkg/<name>/board")
    def board_view(name):
        pkg = schema.load_package(_pkg_path(name))
        result = engine.run_audit(pkg)
        link = (f'&nbsp; <a style="margin-left:10px" href="/pkg/{name}/report">'
                f'Full report view</a>')
        return Response(board.render_board(result, embedded_note=_toolbar(name, link)),
                        mimetype="text/html")

    @app.route("/pkg/<name>/export")
    def export(name):
        path = _pkg_path(name)
        pkg = schema.load_package(path)
        result = engine.run_audit(pkg)
        html = report.render_html(result)
        md = report.render_markdown(result)
        stem = f"continuity-audit-{result['generated']}"
        (path / f"{stem}.html").write_text(html, encoding="utf-8")
        (path / f"{stem}.md").write_text(md, encoding="utf-8")
        (path / f"findings-board-{result['generated']}.html").write_text(
            board.render_board(result), encoding="utf-8")
        buf = io.BytesIO(html.encode("utf-8"))
        return Response(
            buf.getvalue(), mimetype="text/html",
            headers={"Content-Disposition":
                     f'attachment; filename="{name}-{stem}.html"'})

    @app.route("/pkg/<name>/monday", methods=["POST"])
    def monday(name):
        path = _pkg_path(name)
        pkg = schema.load_package(path)
        result = engine.run_audit(pkg)
        try:
            out = monday_push.push(result, pkg)
            return redirect(url_for("overview", name=name,
                                    flash=f"Pushed to monday.com — item '{out['item_name']}' "
                                          f"(id {out['item_id']}) on board {out['board_id']}."))
        except Exception as exc:  # push is optional; surface, don't crash
            payload = monday_push.build_payload(result)
            (path / "monday-payload.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8")
            return redirect(url_for(
                "overview", name=name,
                error=f"monday.com push not completed: {exc} — payload saved to "
                      f"{name}/monday-payload.json (Claude can push it via the monday connector)."))

    return app
