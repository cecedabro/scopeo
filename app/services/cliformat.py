"""Text helpers for the admin command line, pure functions (agent task file: C04-C07)."""

from datetime import datetime


def format_table(headers: list[str], rows: list[list[str]]) -> str:
    """Plain aligned columns.

    1. No rows -> "(none)" (just that text).
    2. Otherwise the header line first, then one line per row. Every column is as wide as its widest
       cell (header included), cells are left-aligned (str.ljust) and joined by two spaces.
    3. Remove trailing spaces from every line (rstrip). Lines are joined by "\\n" with no final newline.
    """
    if not rows:
        return "(none)"
    ncols = len(headers)
    widths = [len(h) for h in headers]
    for row in rows:
        for i in range(ncols):
            widths[i] = max(widths[i], len(row[i]))
    parts: list[str] = []
    parts.append("  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip())
    for row in rows:
        parts.append("  ".join(row[i].ljust(widths[i]) for i in range(ncols)).rstrip())
    return "\n".join(parts)


def expires_text(expires_at: datetime, now: datetime) -> str:
    """How long an invite is still valid. Both datetimes have the same timezone.

    1. seconds = (expires_at - now).total_seconds(); zero or less -> "expired".
    2. Under 3600 -> f"in {minutes} min" (whole minutes, rounded down, but at least 1).
    3. Under 48 hours -> f"in {hours} h" (rounded down).
    4. Otherwise f"in {days} days" (rounded down).
    """
    total_seconds = (expires_at - now).total_seconds()
    if total_seconds <= 0:
        return "expired"
    minutes = int(total_seconds // 60) or 1
    if total_seconds < 3600:
        return f"in {minutes} min"
    hours = int(total_seconds // 3600)
    if total_seconds < 172800:
        return f"in {hours} h"
    days = int(total_seconds // 86400)
    return f"in {days} days"


def short_label(text: str, width: int) -> str:
    """Cut a text to at most `width` characters.

    1. width below 1 -> "".
    2. Text no longer than width -> unchanged.
    3. width == 1 -> "…".
    4. Otherwise the first width - 1 characters, with trailing spaces removed, plus "…".
    """
    if width < 1:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return "…"
    return text[: width - 1].rstrip() + "…"


def invite_message(username: str, link: str, hours: int) -> str:
    """The text the admin sends to a person.

    Exactly two lines joined by "\\n":
    "Hi {username}, here is your personal link for Scopeo: {link}"
    "It works once and expires in {hours} hours. Open it on the device you want to use."
    """
    unit = "hour" if hours == 1 else "hours"
    return f"Hi {username}, here is your personal link for Scopeo: {link}\nIt works once and expires in {hours} {unit}. Open it on the device you want to use."
