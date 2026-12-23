"""What a request says between the moments Seerr reports. Seerr asks Radarr and Sonarr about downloads
every few seconds, and only knows a title is ready once Jellyfin has it. Without this, a film that just
finished downloading would say "Looking for a download" again."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from app.clients.types import Row

FRESH = timedelta(minutes=3)  # a new request: too early to say anything about the search
FINISHING = timedelta(minutes=10)  # download gone from the list: being put in Jellyfin

Seen = dict[tuple[str, int | None], datetime]


def parse_time(raw: object) -> datetime | None:
    try:
        when = datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        return None
    return when.replace(tzinfo=UTC) if when and when.tzinfo is None else when


def settle(row: Row, asked: str | None, seen: Seen, now: datetime) -> Row:
    """The row with a better label where Seerr has nothing to report. `seen` remembers when a title was
    last downloading, and is updated here."""
    key = (row.media_type, row.tmdb_id)
    if row.state in ("downloading", "importing"):
        seen[key] = now
        return row
    if row.label != "Looking for a download":
        return row
    if key in seen and now - seen[key] < FINISHING:
        return replace(row, label="Almost ready")
    when = parse_time(asked)
    if when and now - when < FRESH:
        return replace(row, label="Requested")
    return row
