"""Login on a device through Seerr: right user only, rate limits, no leaks, logout."""

import pytest
from sqlalchemy import select

from app.clients.seerr import SeerrClient
from app.main import app
from app.models import AuditEvent, Device, LoginFailure
from app.web.deps import get_seerr
from tests.helpers import fake_seerr, make_invite, redeem_via_http


@pytest.fixture
def seerr():
    s = fake_seerr({"dad": "correct horse"})
    app.dependency_overrides[get_seerr] = lambda: s
    yield s
    app.dependency_overrides.clear()


def _device(client, db, name="dad"):
    _, raw = make_invite(db, name)
    redeem_via_http(client, raw)


def test_login_ok(client, db, seerr):
    _device(client, db)
    r = client.post("/login", data={"password": "correct horse"}, follow_redirects=False)
    assert r.status_code == 303
    home = client.get("/", follow_redirects=False)
    assert home.status_code == 303 and home.headers["location"] == "/requests"
    device = db.scalar(select(Device))
    assert device.seerr_session and "abc" not in device.seerr_session  # stored encrypted


def test_wrong_password_and_generic_message(client, db, seerr):
    _device(client, db)
    r = client.post("/login", data={"password": "nope"})
    assert r.status_code == 400 and "Wrong username or password" in r.text
    assert "correct horse" not in r.text


def test_username_comes_from_the_invite_not_the_form(client, db):
    s = fake_seerr({"dad": "pw", "mom": "pw2"})
    app.dependency_overrides[get_seerr] = lambda: s
    try:
        _device(client, db, "dad")
        r = client.post("/login", data={"username": "mom", "password": "pw2"})
        assert r.status_code == 400  # mom's password does not open dad's device
    finally:
        app.dependency_overrides.clear()


def test_seerr_account_must_match_the_invited_username(client, db):
    s = fake_seerr({"dad": "pw"}, jellyfin_names={"dad": "someone-else"})
    app.dependency_overrides[get_seerr] = lambda: s
    try:
        _device(client, db)
        assert client.post("/login", data={"password": "pw"}).status_code == 400
        assert db.scalar(select(Device)).seerr_session is None
    finally:
        app.dependency_overrides.clear()


def test_lockout_after_five_failures_per_user(client, db, seerr):
    _device(client, db)
    for _ in range(5):
        client.post("/login", data={"password": "bad"})
    r = client.post(
        "/login", data={"password": "correct horse"}
    )  # even the right one is refused now
    assert r.status_code == 400 and "Too many attempts" in r.text
    assert len(db.scalars(select(LoginFailure)).all()) >= 5


def test_logout_clears_the_seerr_session(client, db, seerr):
    _device(client, db)
    client.post("/login", data={"password": "correct horse"})
    client.post("/logout")
    assert db.scalar(select(Device)).seerr_session is None
    assert "Sign in as" in client.get("/").text


def test_seerr_down_gives_friendly_error(client, db):
    import httpx

    def boom(request):
        raise httpx.ConnectError("down")

    s = SeerrClient("http://seerr.test", transport=httpx.MockTransport(boom))
    app.dependency_overrides[get_seerr] = lambda: s
    try:
        _device(client, db)
        r = client.post("/login", data={"password": "x"})
        assert r.status_code == 400 and "not reachable" in r.text
    finally:
        app.dependency_overrides.clear()


def test_audit_log_has_no_secrets(client, db, seerr):
    _device(client, db)
    client.post("/login", data={"password": "correct horse"})
    client.post("/login", data={"password": "wrong-pass-123"})
    events = db.scalars(select(AuditEvent)).all()
    blob = " ".join(f"{e.event} {e.username} {e.detail}" for e in events)
    assert "correct horse" not in blob and "wrong-pass-123" not in blob and "abc" not in blob
    assert {"invite_created", "invite_redeemed", "login_ok"} <= {e.event for e in events}


def test_cookie_value_is_not_stored_in_clear(client, db, seerr):
    _device(client, db)
    value = client.cookies.get("scopeo_device")
    device = db.scalar(select(Device))
    assert value and value != device.token_hash and value not in device.token_hash
