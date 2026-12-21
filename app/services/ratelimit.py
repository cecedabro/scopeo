"""Slows down guessing. Only failed attempts count, per key (an IP address or a username)."""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import LoginFailure, utcnow
from app.services.errors import UserError

TOO_MANY = "Too many attempts. Try again in a few minutes."


def check(db: Session, bucket: str, key: str, limit: int, minutes: int) -> None:
    """Raise UserError if `key` failed `limit` times in `bucket` during the last `minutes`."""
    since = utcnow() - timedelta(minutes=minutes)
    count = db.scalar(
        select(func.count(LoginFailure.id)).where(
            LoginFailure.bucket == bucket, LoginFailure.key == key, LoginFailure.at > since
        )
    )
    if count >= limit:
        raise UserError(TOO_MANY)


def record_failure(db: Session, bucket: str, key: str) -> None:
    """Count one failed attempt and commit it on its own (survives a rollback of the caller)."""
    db.rollback()
    db.add(LoginFailure(bucket=bucket, key=key))
    db.commit()


def forget_old(db: Session, minutes: int = 60) -> None:
    db.execute(delete(LoginFailure).where(LoginFailure.at < utcnow() - timedelta(minutes=minutes)))
