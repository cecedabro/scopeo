"""Plain-English labels and the rows of the "my requests" list (agent task file: A09-A10)."""

from app.clients.types import MyRequest, Row
from app.services.progress import (
    download_state,
    eta_text,
    exact_percent,
    human_size,
    percent,
    pick_download,
)
from app.services.series import combine_downloads, download_note


def request_label(request_status: int, media_status: int, state: str | None) -> str:
    """TODO (task A09). The short text a person sees for one request. First match wins:

    1. media_status == 5 -> "Ready to watch"
    2. request_status == 3 -> "Declined"
    3. request_status == 1 -> "Waiting for approval"
    4. state == "downloading" -> "Downloading"
    5. state == "importing" -> "Almost ready"
    6. state == "problem" -> "Problem, looking into it"
    7. state == "waiting" -> "Waiting to start"; "connecting" -> "Connecting"
    8. media_status == 4 -> "Partly ready"
    9. media_status == 3 -> "Looking for a download"
    10. otherwise -> "Requested"
    """
    if media_status == 5:
        return "Ready to watch"
    if request_status == 3:
        return "Declined"
    if request_status == 1:
        return "Waiting for approval"
    if state == "downloading":
        return "Downloading"
    if state == "importing":
        return "Almost ready"
    if state == "problem":
        return "Problem, looking into it"
    if state == "connecting":
        return "Connecting"
    if state == "waiting":
        return "Waiting to start"
    if media_status == 4:
        return "Partly ready"
    if media_status == 3:
        return "Looking for a download"
    return "Requested"


def merge_rows(requests: list[MyRequest], titles: dict[int, str]) -> list[Row]:
    """One Row per request: active downloads first, newest first within each group. A request with
    several downloads (the episodes of a series) gets one combined bar and a note."""
    rows = []
    for req in sorted(requests, key=lambda r: r.request_id, reverse=True):
        downloads = list(req.downloads)
        entry = combine_downloads(downloads) if len(downloads) > 1 else pick_download(downloads)
        state = download_state(entry) if entry else None
        title = titles.get(req.tmdb_id, "Unknown title")
        label = request_label(req.request_status, req.media_status, state)

        if entry is not None:
            p = percent(entry.get("size", 0), entry.get("sizeLeft", 0))
            done = exact_percent(entry.get("size", 0), entry.get("sizeLeft", 0))
            e = eta_text(entry.get("timeLeft"))
            s = human_size(entry["size"]) if entry.get("size") else None
        else:
            p = done = e = s = None

        speeds = [d["speed"] for d in downloads if d.get("speed") is not None]
        speed = human_size(sum(speeds)) + "/s" if speeds and state == "downloading" else None
        quiet = state == "connecting" and all(d.get("quiet") for d in downloads)
        note = download_note(downloads)
        rows.append(
            Row(
                title,
                req.media_type,
                label,
                state,
                p,
                e if state != "connecting" else None,  # a guess from when it still moved
                s,
                note,
                req.tmdb_id,
                req.request_id,
                speed,
                quiet,
                done,
            )
        )

    busy = ("downloading", "importing", "connecting")
    active = [r for r in rows if r.state in busy]
    inactive = [r for r in rows if r.state not in busy]
    return active + inactive
