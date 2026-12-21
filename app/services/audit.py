"""The audit log. Callers pass short facts only; never tokens, passwords or cookies."""

from sqlalchemy.orm import Session

from app.models import AuditEvent


def log(db: Session, event: str, username: str | None = None, detail: str = "") -> None:
    """Add an event to the session (the caller commits)."""
    db.add(AuditEvent(event=event, username=username, detail=detail[:200]))
