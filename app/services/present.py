"""Small display helpers for the pages, pure functions (agent task file: B05-B10)."""

from datetime import UTC, datetime  # noqa: F401  (B05 may use these)

from app.clients.types import Row


def relative_time(iso: str | None, now: datetime) -> str | None:
    """Turn an ISO time such as "2026-12-21T20:39:54.000Z" into plain English.

    1. Not a non-empty str, or not parseable -> None. Use datetime.fromisoformat after replacing a
        trailing "Z" by "+00:00". A time without a zone counts as UTC (replace(tzinfo=UTC)).
        `now` is a timezone-aware datetime; seconds = (now - then).total_seconds().
    2. Under 60 seconds, or in the future -> "just now".
    3. Under 3600 -> f"{minutes} min ago" (whole minutes, rounded down).
    4. Under 86400 -> f"{hours} h ago".
    5. Under 172800 -> "yesterday".
    6. Under 30 days (2592000 seconds) -> f"{days} days ago".
    7. Otherwise the date as "YYYY-MM-DD" (then.strftime("%Y-%m-%d")).
    """
    if not isinstance(iso, str) or not iso:
        return None
    try:
        parseable = iso.replace("Z", "+00:00")
        then = datetime.fromisoformat(parseable)
        if then.tzinfo is None:
            then = then.replace(tzinfo=UTC)
    except (ValueError, AttributeError):
        return None
    seconds = (now - then).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    if seconds < 172800:
        return "yesterday"
    if seconds < 2592000:
        return f"{int(seconds // 86400)} days ago"
    return then.strftime("%Y-%m-%d")


def badge_class(label: str) -> str:
    """TODO (task B06). The css class for a request label (one of the labels of request_label()).

    1. "Ready to watch" -> "good".
    2. "Connecting", "Downloading", "Almost ready", "Partly ready" -> "busy".
    3. "Declined", "Problem, looking into it" -> "bad".
    4. Anything else -> "wait".
    """
    if label == "Ready to watch":
        return "good"
    if label in ("Connecting", "Downloading", "Almost ready", "Partly ready"):
        return "busy"
    if label in ("Declined", "Problem, looking into it"):
        return "bad"
    return "wait"


def phase(label: str, soon: object = None) -> str:
    """The stage of a request, for its icon and animation (style.css: data-phase)."""
    if soon and label in ("Looking for a download", "Requested"):
        return "later"
    return {
        "Requested": "looking",
        "Looking for a download": "looking",
        "Waiting to start": "waiting",
        "Waiting for approval": "waiting",
        "Connecting": "connecting",
        "Downloading": "downloading",
        "Almost ready": "almost",
        "Ready to watch": "ready",
        "Declined": "problem",
        "Problem, looking into it": "problem",
    }.get(label, "later")


def label_hint(label: str) -> str | None:
    """The text key of one extra line under a label that does not explain itself, or None."""
    return {
        "Requested": "hint_requested",
        "Looking for a download": "hint_looking",
        "Waiting to start": "hint_waiting",
        "Connecting": "hint_connecting",
        "Almost ready": "hint_almost",
        "Waiting for approval": "hint_approval",
    }.get(label)


def result_action(status: str) -> tuple[str, bool]:
    """What the search page shows for one result: (button text, can request).

    1. "pending" -> ("Already requested", False)
    2. "processing" -> ("On its way", False)
    3. "partial" -> ("Partly available", False)
    4. "available" -> ("Ready to watch", False)
    5. anything else (including "requestable") -> ("Request", True)
    """
    if status == "pending":
        return ("Already requested", False)
    if status == "processing":
        return ("On its way", False)
    if status == "partial":
        return ("Partly available", False)
    if status == "available":
        return ("Ready to watch", False)
    return ("Request", True)


def summary_line(rows: list[Row]) -> str:
    """One sentence above the request list.

    1. No rows -> "No requests yet."
    2. Otherwise f"{n} request" and add "s" unless n == 1.
    3. If any rows have state "downloading" or "importing" (count busy), append f", {busy} downloading".
    4. If any rows have label "Ready to watch" (count ready), append f", {ready} ready".
       Examples: "1 request", "3 requests, 1 downloading, 1 ready".
    """
    n = len(rows)
    if n == 0:
        return "No requests yet."
    part = f"{n} request{'s' if n != 1 else ''}"
    busy = sum(1 for r in rows if r.state in ("downloading", "importing"))
    ready = sum(1 for r in rows if r.label == "Ready to watch")
    if busy:
        part += f", {busy} downloading"
    if ready:
        part += f", {ready} ready"
    return part


def bar_text(
    percent: int | None, eta: str | None, size: str | None, speed: str | None = None
) -> str:
    """Return the text next to a progress bar.

    1. percent is None -> "" (empty string).
    2. Start with f"{percent}%".
    3. If size is truthy append f" of {size}".
    4. If speed is truthy append f", {speed}"; if eta is truthy append f", {eta} left".
       Examples: "42% of 8.1 GB, about 2 h left", "100%", "7% of 1.0 GB".
    """
    if percent is None:
        return ""
    parts = [f"{percent}%"]
    if size:
        parts.append(f" of {size}")
    if speed:
        parts.append(f", {speed}")
    if eta:
        parts.append(f", {eta} left")
    return "".join(parts)


def page_slice(items: list, page: int, per_page: int) -> tuple[list, bool, bool]:
    """One page of a list: (items on that page, has previous, has next).

    1. A page below 1 counts as 1; a per_page below 1 counts as 1. Pages start at 1.
    2. start = (page - 1) * per_page; the items are items[start:start + per_page].
    3. has previous = page > 1; has next = start + per_page < len(items).
       A page past the end gives an empty list, has previous True, has next False.
    """
    if page < 1:
        page = 1
    if per_page < 1:
        per_page = 1
    start = (page - 1) * per_page
    end = start + per_page
    sliced = items[start:end]
    has_prev = page > 1
    has_next = end < len(items)
    return sliced, has_prev, has_next


def device_name(label: str) -> str | None:
    """ "iPhone" for the browser text a device was registered with, or None."""
    for word, name in (
        ("iPhone", "iPhone"),
        ("iPad", "iPad"),
        ("Android", "Android"),
        ("Macintosh", "Mac"),
        ("Windows", "Windows"),
        ("Linux", "Linux"),
    ):
        if word in label:
            return name
    return None
