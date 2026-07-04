"""Command-line interface.

  python -m auditor new <run-name> [--folder-url URL] [--folder-id ID]
  python -m auditor pdftext <run-name> <pdf> [<pdf> ...]
  python -m auditor ingest <run-name>
  python -m auditor audit <run-name> [--html out.html] [--md out.md] [--json out.json]
  python -m auditor monday <run-name> [--payload]
  python -m auditor serve [--port 5000] [--host 127.0.0.1]

All run names live under the runs directory (default ./runs, override with
--runs-dir on any command).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import board, engine, extract, monday_push, pdftext, report, schema


def _run_dir(args) -> Path:
    from .webapp import valid_name
    if not valid_name(args.name):
        sys.exit(f"Invalid run name {args.name!r}: use only letters, digits, '.', '_', '-' "
                 "(max 120 chars). The name becomes a folder and appears in URLs.")
    d = Path(args.runs_dir) / args.name
    return d


def cmd_new(args):
    d = _run_dir(args)
    if (d / "package.json").exists():
        sys.exit(f"{d}/package.json already exists.")
    d.mkdir(parents=True, exist_ok=True)
    (d / "text").mkdir(exist_ok=True)
    pkg = schema.new_package(args.name, args.folder_url or "", args.folder_id or "")
    schema.save_package(pkg, d)
    print(f"Created {d}/package.json (and {d}/text/ for extracted page text).")


def cmd_pdftext(args):
    d = _run_dir(args)
    text_dir = d / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    for pdf in args.pdfs:
        res = pdftext.extract_pages(pdf)
        out = text_dir / (Path(pdf).name + ".pages.json")
        pdftext.save_pages(res, out)
        state = "ok" if res["readable"] else "UNREADABLE (scanned?) — will be flagged for manual review"
        print(f"{Path(pdf).name}: {res['num_pages']} pages, {res['total_chars']} chars -> {out.name}  [{state}]")


def cmd_ingest(args):
    d = _run_dir(args)
    pkg = schema.load_package(d)
    extract.ingest_run_dir(d, pkg)
    schema.save_package(pkg, d)
    docs = pkg.get("documents", [])
    fields = [e for e in pkg.get("fields", []) if schema.usable(e)]
    print(f"Ingested: {len(docs)} documents classified, {len(fields)} fields prefilled "
          f"(all status=extracted — confirm them in the review UI).")
    for doc in docs:
        cls = doc.get("classification") or {}
        flag = "" if doc.get("readable", True) else "  ** UNREADABLE — manual review **"
        print(f"  - {doc.get('file_name')}: {doc.get('type')} "
              f"({cls.get('confidence', '?')}: {cls.get('evidence', '')}){flag}")
    missing = schema.missing_expected_types(pkg)
    if missing:
        print("Expected document types not found: "
              + ", ".join(schema.DOC_TYPES[t]["label"] for t in missing))


def cmd_audit(args):
    d = _run_dir(args)
    pkg = schema.load_package(d)
    result = engine.run_audit(pkg)
    stem = f"continuity-audit-{result['generated']}"
    html_out = Path(args.html) if args.html else d / f"{stem}.html"
    md_out = Path(args.md) if args.md else d / f"{stem}.md"
    board_out = d / f"findings-board-{result['generated']}.html"
    html_out.write_text(report.render_html(result), encoding="utf-8")
    md_out.write_text(report.render_markdown(result), encoding="utf-8")
    board_out.write_text(board.render_board(result), encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    c = result["counts"]
    print(f"Audit of '{args.name}' — {c['CRITICAL']} CRITICAL / {c['HIGH']} HIGH / "
          f"{c['MEDIUM']} MEDIUM / {c['LOW']} LOW; "
          f"{len(result['review_flags'])} unreadable doc(s), {len(result['gaps'])} data gap(s), "
          f"{result['unconfirmed_count']} unconfirmed field(s).")
    for f in result["findings"]:
        print(f"  [{f['severity']}] ({f['rule_id']}) {f['issue']}")
    print(f"Report: {html_out}\nMarkdown: {md_out}\nFindings board: {board_out}")
    if result["unconfirmed_count"]:
        print("NOTE: extraction not fully confirmed — run the review step "
              "(python -m auditor serve) before treating this as final.")


def cmd_monday(args):
    d = _run_dir(args)
    pkg = schema.load_package(d)
    result = engine.run_audit(pkg)
    payload = monday_push.build_payload(result)
    if args.payload:
        print(json.dumps(payload, indent=2))
        return
    out = monday_push.push(result, pkg)
    print(f"Pushed: item '{out['item_name']}' (id {out['item_id']}) on board {out['board_id']}.")


def cmd_serve(args):
    from .webapp import create_app
    app = create_app(args.runs_dir)
    print(f"TGP Closing Auditor UI: http://{args.host}:{args.port}/  (runs dir: {args.runs_dir})")
    app.run(host=args.host, port=args.port, debug=False)


def main(argv=None):
    p = argparse.ArgumentParser(prog="auditor",
                                description="TGP loan-doc continuity auditor (not legal advice).")
    p.add_argument("--runs-dir", default="runs", help="directory holding audit runs (default: runs)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("new", help="create an empty package for a closing folder")
    s.add_argument("name")
    s.add_argument("--folder-url", default="")
    s.add_argument("--folder-id", default="")
    s.set_defaults(fn=cmd_new)

    s = sub.add_parser("pdftext", help="extract per-page text from PDFs into the run's text/ dir")
    s.add_argument("name")
    s.add_argument("pdfs", nargs="+")
    s.set_defaults(fn=cmd_pdftext)

    s = sub.add_parser("ingest", help="classify documents and prefill fields from text/")
    s.add_argument("name")
    s.set_defaults(fn=cmd_ingest)

    s = sub.add_parser("audit", help="run the audit and write the report")
    s.add_argument("name")
    s.add_argument("--html")
    s.add_argument("--md")
    s.add_argument("--json")
    s.set_defaults(fn=cmd_audit)

    s = sub.add_parser("monday", help="optional: push the audit summary to monday.com")
    s.add_argument("name")
    s.add_argument("--payload", action="store_true",
                   help="print the payload JSON instead of calling the API")
    s.set_defaults(fn=cmd_monday)

    s = sub.add_parser("serve", help="start the review/report web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=5000)
    s.set_defaults(fn=cmd_serve)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
