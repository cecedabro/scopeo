"""The tables. Change them only together with a new Alembic migration (never edit an old one)."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    """A person. `username` is their Jellyfin username (Seerr uses the same account)."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    seerr_user_id: Mapped[int | None] = mapped_column(Integer)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    devices: Mapped[list["Device"]] = relationship(back_populates="user")

    __table_args__ = (Index("uq_users_username", func.lower(username), unique=True),)


class Invite(Base):
    """A single-use link. Only the SHA-256 of the token is stored. The user is created when it is redeemed."""

    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    make_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Device(Base):
    """One browser that redeemed an invite. The cookie holds a random token; only its hash is stored.
    `seerr_session` (encrypted) is set after a successful login and cleared on logout or when Seerr
    refuses it."""

    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seerr_session: Mapped[str | None] = mapped_column(Text)
    user: Mapped[User] = relationship(back_populates="devices")


class LoginFailure(Base):
    """A failed attempt, for rate limiting. `bucket` says what was tried, `key` who (an IP or a username)."""

    __tablename__ = "login_failures"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bucket: Mapped[str] = mapped_column(String(24))
    key: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_login_failures_lookup", "bucket", "key", "at"),)


class AuditEvent(Base):
    """What happened, for the admin: invites, logins, devices. Never contains tokens or passwords."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    event: Mapped[str] = mapped_column(String(40))
    username: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(String(200), default="")


class CinemaFilm(Base):
    """One film on the homepage of De Uitkijk. `title` and `year` are the cinema's; the fields from `tmdb_id`
    on are the film it turned out to be, empty when that is not known. `looked_at`: when we last tried."""

    __tablename__ = "cinema_films"
    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    year: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)
    tmdb_id: Mapped[int | None] = mapped_column(Integer)
    film_title: Mapped[str | None] = mapped_column(Text)
    film_year: Mapped[str | None] = mapped_column(String(4))
    poster_url: Mapped[str | None] = mapped_column(Text)
    looked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DownloadEvent(Base):
    """One step in the life of a request: asked, found, connecting, downloading and so on
    (services/downloads.py). `download_id` is the torrent, empty for what a person did."""

    __tablename__ = "download_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(5))  # "movie" or "tv"
    tmdb_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(300), default="")
    download_id: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (Index("ix_download_events_title", "kind", "tmdb_id", "id"),)
