"""The gate: one identical locked page for everything without a valid device cookie."""

import base64
import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.main import app
from app.models import Device, Invite, utcnow
from app.web.gate import BLANK_BODY, COOKIE
from tests.helpers import make_invite, redeem_via_http

PATHS = [
    "/",
    "/login",
    "/logout",
    "/static/style.css",
    "/nope",
    "/admin",
    "/api/v1/user",
    "/i",
    "/_r",
    "/healthz",
    "/docs",
    "/openapi.json",
    "/.env",
    "/favicon.ico",
]


def _sig(r):
    return (r.status_code, r.content, dict(r.headers))


def _same_headers(a, b):
    drop = {"content-length"}
    return {k: v for k, v in a.items() if k not in drop} == {
        k: v for k, v in b.items() if k not in drop
    }


@pytest.mark.parametrize("method", ["GET", "POST", "HEAD", "PUT", "DELETE"])
def test_every_path_is_the_same_blank_page_without_a_cookie(client, method):
    baseline = None
    for path in PATHS:
        r = client.request(method, path, headers={"x-forwarded-for": "1.2.3.4"})
        if method == "HEAD":
            assert r.status_code == 404
            continue
        assert r.status_code == 404, (method, path)
        assert r.content == BLANK_BODY, (method, path)
        if baseline is None:
            baseline = r
        assert _same_headers(r.headers, baseline.headers), (method, path)


def test_locked_page_says_how_to_get_in_and_nothing_about_what_is_behind_it(client):
    r = client.get("/")
    text = r.text.split("</style>")[1].lower()
    assert "invite link" in text and "uitnodigingslink" in text
    for word in ("jellyfin", "seerr", "password", "movie", "download"):
        assert word not in text
    assert "server" not in r.headers or "uvicorn" not in r.headers["server"].lower()
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-robots-tag"].startswith("noindex")


def test_unknown_or_garbage_cookie_is_blank(client):
    for value in ["", "x", "a" * 500, "' OR 1=1 --", "../../etc/passwd"]:
        client.cookies.set(COOKIE, value)
        r = client.get("/")
        assert r.status_code == 404 and r.content == BLANK_BODY
    client.cookies.clear()


def test_healthz_only_from_inside_the_cluster(client):
    assert client.get("/healthz").text == "ok"
    for header in ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded"):
        r = client.get("/healthz", headers={header: "1.2.3.4"})
        assert r.status_code == 404 and r.content == BLANK_BODY


def test_cross_site_post_is_blank(client, db):
    _, raw = make_invite(db)
    r = client.post("/_r", json={"t": raw}, headers={"origin": "https://evil.example"})
    assert r.status_code == 404 and r.content == BLANK_BODY
    r = client.post("/_r", json={"t": raw}, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 404
    assert db.scalar(select(Invite).where(Invite.used_at.is_not(None))) is None


def test_with_a_cookie_the_real_site_appears(client, db):
    _, raw = make_invite(db, "dad")
    r = redeem_via_http(client, raw)
    assert r.status_code == 200 and COOKIE in client.cookies
    page = client.get("/")
    assert page.status_code == 200 and "Sign in as" in page.text and "dad" in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "unsafe-inline" not in page.headers["content-security-policy"]


def test_cookie_flags(client, db):
    _, raw = make_invite(db)
    r = redeem_via_http(client, raw)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=31536000" in cookie


def test_revoked_device_is_blank_again(client, db):
    _, raw = make_invite(db)
    redeem_via_http(client, raw)
    assert client.get("/").status_code == 200
    db.execute(update(Device).values(revoked_at=utcnow()))
    db.commit()
    assert client.get("/").content == BLANK_BODY


def test_disabled_user_is_blank(client, db):
    from app.services import devices

    _, raw = make_invite(db)
    redeem_via_http(client, raw)
    devices.disable_user(db, "dad")
    assert client.get("/").content == BLANK_BODY
    assert client.get("/static/style.css").content == BLANK_BODY


def test_static_files_are_gated(client):
    r = client.get("/static/style.css")
    assert r.status_code == 404 and r.content == BLANK_BODY


def test_app_has_no_docs_or_openapi():
    c = TestClient(app)
    assert c.get("/docs").content == BLANK_BODY and c.get("/openapi.json").content == BLANK_BODY


def test_locked_page_carries_the_stylesheet_and_its_csp_allows_exactly_that(client):
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    assert "unsafe-inline" not in csp
    for tag, directive in (("style", "style-src"), ("script", "script-src")):
        body = r.text.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"{directive} 'sha256-{digest}'" in csp
    assert "--accent" in r.text and "/*" not in r.text.split("</style>")[0]
