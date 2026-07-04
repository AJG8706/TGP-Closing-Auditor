from pathlib import Path

from auditor import board, engine, schema

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo-package"


def test_board_renders_with_color_and_text_cues():
    result = engine.run_audit(schema.load_package(DEMO))
    html = board.render_board(result)
    # severity is never color-alone: chips carry icon + text label
    assert 'data-filter-sev="CRITICAL"' in html
    assert "Cannot close/purchase until resolved" in html
    # cards carry machine-readable severity/category/tier for the filters
    assert 'data-sev="CRITICAL"' in html and 'data-cat="Property"' in html
    assert 'data-tier="1"' in html
    # needs-review lane covers the unreadable servicing agreement
    assert "NEEDS REVIEW" in html and "Servicing Agreement (scan).pdf" in html
    # grouping controls + search + disclaimer present
    assert 'id="groupby"' in html and 'id="q"' in html
    assert "not legal advice" in html.lower()
    # category dots come from the validated categorical palette
    for hexv in ("#2a78d6", "#1baf7a", "#eda100"):
        assert hexv in html
