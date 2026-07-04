"""Security regression tests for the web UI hardening.

Covers the three findings from the security review:
  * name charset validation (path-traversal + HTML-metacharacter defense)
  * Host allow-list (DNS-rebinding defense)
  * Origin/Referer check on state-changing POSTs (CSRF defense)
"""

import shutil
from pathlib import Path

import pytest

from auditor import schema
from auditor.webapp import create_app, valid_name

DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo-package"


@pytest.fixture()
def client(tmp_path):
    runs = tmp_path / "runs"
    shutil.copytree(DEMO, runs / "demo")
    app = create_app(runs)
    app.config.update(TESTING=True)
    return app.test_client()


LOCAL = {"Host": "127.0.0.1:5000"}


def test_valid_name_rejects_traversal_and_html():
    assert valid_name("lot-15-smith_ranch.v2")
    assert not valid_name("..")
    assert not valid_name("../etc")
    assert not valid_name('x"><img src=y onerror=alert(1)>')
    assert not valid_name("a/b")
    assert not valid_name("")


def test_report_and_board_serve_on_loopback(client):
    for path in ("/", "/pkg/demo", "/pkg/demo/review",
                 "/pkg/demo/report", "/pkg/demo/board"):
        r = client.get(path, headers=LOCAL)
        assert r.status_code == 200, path


def test_foreign_host_blocked_dns_rebinding(client):
    # A rebound name still arrives with its own Host header.
    r = client.get("/pkg/demo/report", headers={"Host": "evil.com"})
    assert r.status_code == 403
    r = client.get("/", headers={"Host": "attacker.example:5000"})
    assert r.status_code == 403


def test_post_without_origin_refused_csrf(client):
    r = client.post("/pkg/demo/review", headers=LOCAL,
                    data={"action": "save_confirm"})
    assert r.status_code == 403


def test_post_cross_origin_refused_csrf(client):
    r = client.post("/pkg/demo/review",
                    headers={**LOCAL, "Origin": "http://evil.com"},
                    data={"action": "save_confirm"})
    assert r.status_code == 403


def test_post_same_origin_allowed(client):
    r = client.post("/pkg/demo/review",
                    headers={**LOCAL, "Origin": "http://127.0.0.1:5000"},
                    data={}, follow_redirects=False)
    assert r.status_code == 200


def test_unknown_and_unsafe_names_404(client):
    assert client.get("/pkg/nope", headers=LOCAL).status_code == 404
    # werkzeug decodes %2e%2e -> .. before the view; charset check still 404s
    assert client.get("/pkg/%2e%2e", headers=LOCAL).status_code in (404, 400)
