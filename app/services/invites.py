"""Invite links: created by the admin (CLI), single use, bound to one username, expiring.

The link is `BASE_URL/i#<token>`. The token sits after the `#` so it never reaches a server log or a
Referer header, and a chat app that "previews" the link fetches only the blank page: the token is
redeemed by a POST from the page's script (see web/gate.py).
"""

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import crypto
from app.config import Settings
from app.models import Device, Invite, User, utcnow
from app.services import audit
from app.services.errors import UserError


def clean_username(raw: str) -> str:
    name = (raw or "").strip()
    if not name or len(name) > 64 or any(c.isspace() or c in "<>&\"'" for c in name):
        raise UserError("That is not a valid username.")
    return name


def create(
    db: Session, settings: Settings, username: str, hours: int | None = None, admin: bool = False
) -> tuple[Invite, str]:
    """Make an invite and return it with the raw token (shown once, never stored)."""
    username = clean_username(username)
    raw = crypto.new_token()
    invite = Invite(
        username=username,
        token_hash=crypto.hash_token(raw),
        make_admin=admin,
        expires_at=utcnow() + timedelta(hours=hours or settings.invite_hours),
    )
    db.add(invite)
    audit.log(db, "invite_created", username, f"admin={admin}")
    db.commit()
    return invite, raw


def link(settings: Settings, raw: str) -> str:
    return f"{settings.base_url.rstrip('/')}/i#{raw}"


def revoke(db: Session, invite_id: int) -> bool:
    n = db.execute(
        update(Invite)
        .where(Invite.id == invite_id, Invite.used_at.is_(None), Invite.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    ).rowcount
    if n:
        audit.log(db, "invite_revoked", None, f"id={invite_id}")
    db.commit()
    return bool(n)


def redeem(db: Session, raw: str, label: str = "") -> tuple[User, str] | None:
    """Burn the invite and make a device. Returns (user, raw device token) or None if the token is
    unknown, used, revoked or expired. The burn is ONE atomic UPDATE, so two devices opening the same
    link at the same moment cannot both win; if anything after it fails, the transaction rolls the
    burn back too."""
    try:
        row = db.execute(
            update(Invite)
            .where(
                Invite.token_hash == crypto.hash_token(raw),
                Invite.used_at.is_(None),
                Invite.revoked_at.is_(None),
                Invite.expires_at > utcnow(),
            )
            .values(used_at=utcnow())
            .returning(Invite.id, Invite.username, Invite.make_admin)
        ).first()
        if row is None:
            db.rollback()
            return None
        _, username, make_admin = row
        user = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
        if user is None:
            user = User(username=username, is_admin=make_admin)
            db.add(user)
            db.flush()
        elif make_admin and not user.is_admin:
            user.is_admin = True
        if not user.is_active:
            db.rollback()
            return None
        device_token = crypto.new_token()
        db.add(
            Device(user_id=user.id, token_hash=crypto.hash_token(device_token), label=label[:120])
        )
        audit.log(db, "invite_redeemed", user.username, "")
        db.commit()
        return user, device_token
    except IntegrityError:  # two different invites for a brand-new user at the same instant
        db.rollback()
        return None
