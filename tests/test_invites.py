"""Invites: single use, expiry, revoke, hashing, concurrency, rate limit."""

import threading
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.db import SessionLocal
from app.main import app
from app.models import Device, Invite, User, utcnow
from app.services import invites
from app.web.gate import BLANK_BODY, COOKIE
from tests.helpers import make_invite, redeem_via_http


def test_token_is_stored_hashed_only(db):
    invite, raw = make_invite(db)
    assert raw not in invite.token_hash and len(raw) >= 40
    assert db.scalar(select(Invite).where(Invite.token_hash == raw)) is None


def test_single_use(client, db):
    _, raw = make_invite(db)
    assert redeem_via_http(client, raw).status_code == 200
    other = TestClient(app)
    r = redeem_via_http(other, raw)
    assert r.status_code == 404 and r.content == BLANK_BODY and COOKIE not in other.cookies


def test_expired_invite(client, db):
    invite, raw = make_invite(db)
    db.execute(update(Invite).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert redeem_via_http(client, raw).status_code == 404
    assert db.scalar(select(Device)) is None


def test_revoked_invite(client, db):
    invite, raw = make_invite(db)
    assert invites.revoke(db, invite.id)
    assert redeem_via_http(client, raw).status_code == 404
    assert not invites.revoke(db, invite.id)


def test_invite_lifetime_default_48h(db):
    invite, _ = make_invite(db)
    assert timedelta(hours=47, minutes=59) < invite.expires_at - utcnow() <= timedelta(hours=48)


def test_user_created_on_redeem_bound_to_username(client, db):
    _, raw = make_invite(db, "Dad", admin=False)
    assert db.scalar(select(User)) is None
    redeem_via_http(client, raw)
    user = db.scalar(select(User))
    assert user.username == "Dad" and not user.is_admin


def test_second_invite_same_user_reuses_user(client, db):
    _, a = make_invite(db, "dad")
    _, b = make_invite(db, "DAD")
    redeem_via_http(client, a)
    redeem_via_http(TestClient(app), b)
    assert len(db.scalars(select(User)).all()) == 1
    assert len(db.scalars(select(Device)).all()) == 2


def test_admin_flag(client, db):
    _, raw = make_invite(db, "root", admin=True)
    redeem_via_http(client, raw)
    assert db.scalar(select(User)).is_admin


def test_preview_fetch_does_not_burn_the_link(client, db):
    """A chat app previewing the link only does GET /i (the token is in the fragment, never sent)."""
    invite, raw = make_invite(db)
    r = client.get("/i", headers={"user-agent": "WhatsApp/2.23"})
    assert r.content == BLANK_BODY
    assert db.get(Invite, invite.id).used_at is None
    assert redeem_via_http(client, raw).status_code == 200


def test_concurrent_redeem_exactly_one_wins(db):
    _, raw = make_invite(db)
    results = []
    barrier = threading.Barrier(8)

    def go():
        with SessionLocal() as s:
            barrier.wait()
            results.append(invites.redeem(s, raw, "t"))

    threads = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(r is not None for r in results) == 1
    assert len(db.scalars(select(Device)).all()) == 1


def test_bad_bodies_are_blank_and_counted(client):
    for body in [None, "x", {"t": 5}, {"t": "short"}, {"t": "a" * 500}, {}]:
        r = client.post("/_r", json=body)
        assert r.status_code == 404 and r.content == BLANK_BODY
    r = client.post("/_r", content=b"not json", headers={"content-type": "application/json"})
    assert r.status_code == 404


def test_rate_limit_blocks_guessing_even_a_valid_token(client, db):
    _, raw = make_invite(db)
    for i in range(10):
        client.post("/_r", json={"t": "x" * 40 + str(i)})
    r = redeem_via_http(client, raw)  # valid, but this address failed too often
    assert r.status_code == 404 and r.content == BLANK_BODY
    assert db.scalar(select(Device)) is None


def test_clean_username_rules(db):
    import pytest

    from app.services.errors import UserError

    for bad in ["", "  ", "a b", "<x>", "x" * 65]:
        with pytest.raises(UserError):
            invites.clean_username(bad)
    assert invites.clean_username(" dad ") == "dad"


def test_link_format():
    from app.config import get_settings

    assert invites.link(get_settings(), "TOKEN") == "http://testserver/i#TOKEN"
