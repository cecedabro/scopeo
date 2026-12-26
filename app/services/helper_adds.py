"""Requests that the film helper made for someone, and how we know later that it was the helper."""

from sqlalchemy import select

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient
from app.db import SessionLocal
from app.models import AuditEvent, Device
from app.services import audit, downloads, seasons

EVENT = "helper_requested"  # detail: "<number of the request> <kind> <tmdb id> <title>"


def add(
    seerr: SeerrClient, cookie: str, device: Device, kind: str, tmdb: int, title: str, season: int
) -> int | None:
    """Make the request as this person. Its number, or None when there was nothing left to ask for."""
    one = seasons.seasons_body(tmdb, [season]) if season else None
    body = one or seerr_parse.request_body(tmdb, kind)
    number = seerr.post("/api/v1/request", cookie, json=body).get("id")
    if not isinstance(number, int):
        return None
    name = device.user.username
    with SessionLocal() as db:
        audit.log(db, EVENT, name, f"{number} {kind} {tmdb} {title}"[:200])
        downloads.record(db, kind, tmdb, title, "requested", f"{name}, film helper")
        db.commit()
    return number


def numbers(db, username: str) -> set[int]:
    """The requests of this person that the helper made. The audit log is never cleaned up, so they stay known."""
    q = select(AuditEvent.detail).where(AuditEvent.event == EVENT, AuditEvent.username == username)
    return {int(detail.split(" ", 1)[0]) for detail in db.scalars(q)}
