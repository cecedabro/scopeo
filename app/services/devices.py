"""Devices: the long-lived, revocable cookie that is the only way past the blank page."""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app import crypto
from app.config import Settings
from app.models import Device, User, utcnow
from app.services import audit

TOUCH_EVERY = timedelta(hours=6)


def find(db: Session, raw: str, settings: Settings) -> Device | None:
    """The active device for this cookie value, or None (unknown, revoked, expired or user disabled)."""
    if not raw or len(raw) > 200:
        return None
    device = db.scalar(
        select(Device)
        .options(joinedload(Device.user))
        .where(Device.token_hash == crypto.hash_token(raw), Device.revoked_at.is_(None))
    )
    if device is None or not device.user.is_active:
        return None
    if utcnow() - device.last_seen_at > timedelta(days=settings.device_days):
        return None
    return device


def touch(db: Session, device: Device) -> None:
    if utcnow() - device.last_seen_at > TOUCH_EVERY:
        device.last_seen_at = utcnow()
        db.commit()


def revoke(db: Session, device_id: int) -> bool:
    n = db.execute(
        update(Device)
        .where(Device.id == device_id, Device.revoked_at.is_(None))
        .values(revoked_at=utcnow(), seerr_session=None)
    ).rowcount
    if n:
        audit.log(db, "device_revoked", None, f"id={device_id}")
    db.commit()
    return bool(n)


def of_user(db: Session, user_id: int) -> list[Device]:
    """The devices that still have access, last used first."""
    return list(
        db.scalars(
            select(Device)
            .where(Device.user_id == user_id, Device.revoked_at.is_(None))
            .order_by(Device.last_seen_at.desc())
        )
    )


def disable_user(db: Session, username: str) -> bool:
    user = db.scalar(select(User).where(User.username.ilike(username)))
    if user is None:
        return False
    user.is_active = False
    db.execute(
        update(Device)
        .where(Device.user_id == user.id, Device.revoked_at.is_(None))
        .values(revoked_at=utcnow(), seerr_session=None)
    )
    audit.log(db, "user_disabled", user.username, "")
    db.commit()
    return True


def set_seerr_session(db: Session, device: Device, cookie: str | None) -> None:
    device.seerr_session = crypto.encrypt(cookie) if cookie else None
    db.commit()


def seerr_cookie(device: Device) -> str | None:
    return crypto.decrypt(device.seerr_session) if device.seerr_session else None
