"""Several downloads for one request, for example the episodes of a series, pure functions
(agent task file: C01-C03). An "entry" is one item of Seerr's `media.downloadStatus`."""

from app.services.progress import download_state  # noqa: F401  (C02 and C03 use it)


def time_to_seconds(time_left: str | None) -> int | None:
    """Seerr's "HH:MM:SS" as seconds.

    1. Not a str -> None.
    2. Split on ":"; there must be exactly three parts and each part must be non-empty and made only
       of the ASCII digits 0-9 (no signs, no spaces), else None.
    3. Return hours * 3600 + minutes * 60 + seconds (hours may be more than 24, minutes and seconds
       are not range checked).
    """
    if not isinstance(time_left, str):
        return None
    parts = time_left.split(":")
    if len(parts) != 3:
        return None
    for part in parts:
        if not part or not all(c in "0123456789" for c in part):
            return None
    h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    return h * 3600 + m * 60 + s


def combine_downloads(entries: list[dict]) -> dict | None:
    """Fold the downloads of one request into one entry, to show one progress bar.

    1. No entries -> None.
    2. size = the sum of entry.get("size") or 0; sizeLeft = the sum of entry.get("sizeLeft") or 0.
    3. status: if any entry has download_state "downloading" -> "downloading"; else if any has
        "problem" -> "failed"; else if any has "connecting" -> "connecting"; else if all have "importing" -> "completed"; else "paused".
    4. timeLeft: the entry["timeLeft"] string with the largest time_to_seconds (ignore entries where
        that is None); None when there is none.
    5. Return {"size": ..., "sizeLeft": ..., "status": ..., "timeLeft": ...} with exactly these keys.
    """
    if not entries:
        return None

    size = sum(e.get("size") or 0 for e in entries)
    size_left = sum(e.get("sizeLeft") or 0 for e in entries)

    states = [download_state(e) for e in entries]
    if "downloading" in states:
        status = "downloading"
    elif "problem" in states:
        status = "failed"
    elif "connecting" in states:
        status = "connecting"
    elif all(s == "importing" for s in states):
        status = "completed"
    else:
        status = "paused"

    valid = [(e.get("timeLeft"), time_to_seconds(e.get("timeLeft"))) for e in entries]
    valid = [(tl, secs) for tl, secs in valid if secs is not None]
    time_left = max(valid, key=lambda x: x[1])[0] if valid else None

    return {"size": size, "sizeLeft": size_left, "status": status, "timeLeft": time_left}


def download_note(entries: list[dict]) -> str | None:
    """A short text about how many downloads a request has.

    1. Fewer than 2 entries -> None.
    2. Count the entries per download_state: "downloading", "importing", "connecting",
       "waiting", "problem".
    3. Text: f"{len(entries)} downloads: " followed by the non-zero counts joined with ", ", each as
       f"{count} {state}" in that order.
       Example: "4 downloads: 2 downloading, 1 importing, 1 waiting".
    """
    if len(entries) < 2:
        return None

    states_order = ["downloading", "importing", "connecting", "waiting", "problem"]
    counts = {s: 0 for s in states_order}
    for e in entries:
        ds = download_state(e)
        if ds in counts:
            counts[ds] += 1

    parts = [f"{counts[s]} {s}" for s in states_order if counts[s] > 0]
    return f"{len(entries)} downloads: {', '.join(parts)}"
