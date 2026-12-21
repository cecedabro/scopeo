"""Plain-English labels and the rows of the "my requests" list (agent task file: A09-A10)."""

from app.clients.types import MyRequest, Row
from app.services.progress import (  # noqa: F401  (the agent uses these in A10)
    download_state,
    eta_text,
    human_size,
    percent,
    pick_download,
)


def request_label(request_status: int, media_status: int, state: str | None) -> str:
    """TODO (task A09). The short text a person sees for one request. First match wins:

    1. media_status == 5 -> "Ready to watch"
    2. request_status == 3 -> "Declined"
    3. request_status == 1 -> "Waiting for approval"
    4. state == "downloading" -> "Downloading"
    5. state == "importing" -> "Almost ready"
    6. state == "problem" -> "Problem, looking into it"
    7. state == "waiting" -> "Waiting to start"
    8. media_status == 4 -> "Partly ready"
    9. media_status == 3 -> "Searching for a source"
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
    if state == "waiting":
        return "Waiting to start"
    if media_status == 4:
        return "Partly ready"
    if media_status == 3:
        return "Searching for a source"
    return "Requested"


def merge_rows(requests: list[MyRequest], titles: dict[int, str]) -> list[Row]:
    """TODO (task A10). One Row per request, in display order.

    1. Sort requests newest first (highest request_id first).
    2. entry = pick_download(list(request.downloads)); state = download_state(entry) if entry else None.
    3. title = titles.get(request.tmdb_id, "Unknown title"); label = request_label(...).
    4. With an entry: percent = percent(entry.get("size", 0), entry.get("sizeLeft", 0)),
       eta = eta_text(entry.get("timeLeft")), size = human_size(entry["size"]) when entry has a truthy
       "size"; without an entry (or without size) those three are None.
    5. Final order: rows whose state is "downloading" or "importing" first, all other rows after them;
       inside each group keep the newest-first order of step 1 (a stable sort).
    """
    sorted_reqs = sorted(requests, key=lambda r: r.request_id, reverse=True)

    rows = []
    for req in sorted_reqs:
        entry = pick_download(list(req.downloads))
        state = download_state(entry) if entry else None
        title = titles.get(req.tmdb_id, "Unknown title")
        label = request_label(req.request_status, req.media_status, state)

        if entry is not None:
            p = percent(entry.get("size", 0), entry.get("sizeLeft", 0))
            e = eta_text(entry.get("timeLeft"))
            s = human_size(entry["size"]) if entry.get("size") else None
        else:
            p = e = s = None

        rows.append(Row(title, req.media_type, label, state, p, e, s))

    active = [r for r in rows if r.state in ("downloading", "importing")]
    inactive = [r for r in rows if r.state not in ("downloading", "importing")]
    return active + inactive
