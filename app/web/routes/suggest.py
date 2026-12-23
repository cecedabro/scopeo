"""The list under the search box while someone types: a piece of HTML that app.js puts there."""

import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import Response

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError
from app.clients.types import SearchResult
from app.models import Device
from app.services import devices, filters, inputs, suggest
from app.web.deps import get_seerr, require_device
from app.web.page import render

router = APIRouter()
PAGES = 15  # of 20 titles, for each of the four lists
KEEP = 24 * 3600


class _Known:
    """Well-known titles, the same for everyone and fetched once a day."""

    titles: list[SearchResult] = []
    loaded = 0.0
    lock = threading.Lock()


def warm(seerr: SeerrClient, cookie: str) -> None:
    """Fetch the well-known titles when there are none yet or they are a day old."""
    if _Known.titles and time.monotonic() - _Known.loaded < KEEP:
        return
    if not _Known.lock.acquire(blocking=False):
        return  # someone else is already fetching
    try:
        wanted = [
            (section, order, page)
            for section, order in (
                ("movies", "popularity.desc"),
                ("tv", "popularity.desc"),
                ("movies", "vote_count.desc"),
                ("tv", "vote_count.desc"),
            )
            for page in range(1, PAGES + 1)
        ]

        def fetch(want):
            section, order, page = want
            raw = seerr.discover(cookie, section, sortBy=order, page=page, voteCountGte=300)
            return filters.without_noise(seerr_parse.parse_search(raw))

        with ThreadPoolExecutor(4) as pool:
            pages = list(pool.map(fetch, wanted))
        lists = [
            [r for page in pages[i : i + PAGES] for r in page] for i in range(0, len(pages), PAGES)
        ]
        _Known.titles = suggest.mix(*lists)
        _Known.loaded = time.monotonic()
    except SeerrError:
        pass  # the next visit tries again; typing still works through the normal search
    finally:
        _Known.lock.release()


def known(query: str) -> list[SearchResult]:
    return suggest.matches(_Known.titles, query)


@router.get("/suggest")
def suggestions(
    request: Request,
    background: BackgroundTasks,
    q: str = "",
    device: Device = Depends(require_device),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    typed = " ".join(q.split())[:100]
    if cookie is None or not typed:
        return Response(status_code=204)
    background.add_task(warm, seerr, cookie)
    found: list[SearchResult] = []
    sure = known(typed)
    query = inputs.clean_query(typed)
    # One or two letters are only looked up when the list of known titles is not there yet.
    if query and len(sure) < suggest.LIMIT and (len(query) >= 3 or not _Known.titles):
        with contextlib.suppress(SeerrError):
            found = seerr_parse.parse_search(seerr.search(cookie, query))
    items = suggest.combine(sure, found)
    if not items:  # a typing error, most likely
        items = next(filter(None, map(known, filters.looser_queries(typed))), [])[: suggest.LIMIT]
    if not items:
        return Response(status_code=204)
    return render(request, "_suggest.html", items=items)
