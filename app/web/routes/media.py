"""Search, request and "my requests" pages. All data comes from Seerr as the signed-in user."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import NamedTuple
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrForbidden, SeerrSessionExpired
from app.clients.types import Details, MyRequest, SearchResult
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import (
    cinema_list,
    devices,
    downloads,
    filters,
    helper_adds,
    inputs,
    labels,
    present,
    quality,
    release,
    seasons,
    status,
    texts,
)
from app.web.deps import Keys, get_keys, get_seerr, get_watcher, require_device
from app.web.page import language, render
from app.web.routes.cinema import as_results, match_later, movie_states
from app.web.routes.suggest import known, warm

router = APIRouter()
MAX_PAGE = 500  # TMDB's own limit
NEWEST = 12
SHELF = 20  # films of De Uitkijk on the first page; the rest is on /uitkijk
UNAVAILABLE = 503  # not 502 or 504: Cloudflare replaces those pages with its own
DONE = ("cancelled", "removed", "deleted")  # what /requests can say was just done
# Labels for which it pays to look at the downloads more often.
ON_ITS_WAY = (
    "Requested",
    "Looking for a download",
    "Waiting to start",
    "Connecting",
    "Downloading",
    "Almost ready",
)
MANY_SEASONS = 5  # above this, choosing seasons is the main button instead of "all seasons"
# name -> TMDB genre id for films, and for series (None: no such genre there)
GENRES = {
    "comedy": (35, 35),
    "thriller": (53, None),
    "drama": (18, 18),
    "family": (10751, 10751),
    "action": (28, 10759),
    "crime": (80, 80),
    "romance": (10749, None),
    "documentary": (99, 99),
}


class Card(NamedTuple):
    title: str
    poster: str | None
    year: str | None
    soon: tuple[str, date | None] | None


# Titles and posters practically never change. A title that is not out yet is not kept: its date moves.
_CARDS: dict[tuple[str, int], Card] = {}
# When a title was last seen nearly downloaded, by anyone.
_DOWNLOADING: status.Seen = {}


def problem(
    request: Request,
    device: Device,
    status: int,
    message: str = "try_again",
    back: str | None = None,
):
    name = device.user.username
    return render(request, "problem.html", status, username=name, message=message, back=back)


def signed_out(db: Session, device: Device) -> RedirectResponse:
    devices.set_seerr_session(db, device, None)
    return RedirectResponse("/", status_code=303)


def known_card(seerr: SeerrClient, cookie: str, media_type: str, tmdb_id: int):
    """What a card or a request row shows of one title, or None when Seerr cannot say."""
    key = (media_type, tmdb_id)
    if key in _CARDS:
        return _CARDS[key]
    try:
        raw = seerr.media_details(cookie, tmdb_id, media_type)
    except SeerrError:
        return None
    details = seerr_parse.parse_details(raw, tmdb_id, media_type)
    if details is None:
        return None
    soon = release.soon(raw, media_type, date.today())
    card = Card(details.title, details.poster_url, details.year, soon)
    if soon is None:
        _CARDS[key] = card
    return card


def _newest(seerr: SeerrClient, cookie: str) -> list[SearchResult]:
    """The row "New in Jellyfin". The page is fine without it, so problems leave it empty."""
    try:
        items = seerr.newest_available(cookie, NEWEST).get("results", [])
    except SeerrError:
        return []
    keys = [(m["mediaType"], m["tmdbId"], m.get("status")) for m in items if m.get("tmdbId")]
    with ThreadPoolExecutor(6) as pool:
        cards = list(pool.map(lambda k: known_card(seerr, cookie, k[0], k[1]), keys))
    return [
        SearchResult(
            tmdb,
            kind,
            card.title,
            card.year,
            "",
            card.poster,
            seerr_parse.STATUSES.get(status, "available"),
        )
        for (kind, tmdb, status), card in zip(keys, cards, strict=True)
        if card
    ]


@router.get("/requests")
def my_requests(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    keys: Keys | None = Depends(get_keys),
    watcher: downloads.Watcher | None = Depends(get_watcher),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    try:
        raw = seerr.my_requests(cookie, device.user.seerr_user_id)
        mine = [_newer(watcher, seerr_parse.parse_request(r)) for r in raw.get("results", [])]
        titles, posters, soon = {}, {}, {}
        for req in mine:
            card = known_card(seerr, cookie, req.media_type, req.tmdb_id)
            if card:
                titles[req.tmdb_id] = card.title
                posters[(req.media_type, req.tmdb_id)] = card.poster
                soon[(req.media_type, req.tmdb_id)] = card.soon
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE)
    asked_at = {
        (m.media_type, m.tmdb_id): m.asked for m in sorted(mine, key=lambda m: m.request_id)
    }
    now = datetime.now(UTC)
    rows = [
        status.settle(r, asked_at.get((r.media_type, r.tmdb_id)), _DOWNLOADING, now)
        for r in labels.merge_rows(mine, titles)
    ]
    if watcher and any(r.label in ON_ITS_WAY for r in rows):
        watcher.watch()
    lang = language(request)
    asked = None
    if request.query_params.get("requested") == "1":
        picked = seasons.parse_seasons(request.query_params.get("seasons", "").split(","))
        asked = texts.translate_season_text(seasons.season_text(picked), lang) if picked else ""
    return render(
        request,
        "requests.html",
        username=device.user.username,
        rows=rows,
        by_helper=helper_adds.numbers(db, device.user.username),
        posters=posters,
        soon=soon,
        active="requests",
        summary=texts.translate_summary(present.summary_line(rows), lang),
        asked=asked,
        can_remove=keys is not None,
        done=done if (done := request.query_params.get("done")) in DONE else None,
    )


@router.get("/discover")
def discover(
    request: Request,
    background: BackgroundTasks,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    try:
        with ThreadPoolExecutor(5) as pool:
            states = pool.submit(_or_empty, movie_states, seerr, cookie)
            newest = pool.submit(_newest, seerr, cookie)
            trending = pool.submit(seerr.discover, cookie, "trending")
            movies = pool.submit(seerr.discover, cookie, "movies", voteCountGte=500)
            series = pool.submit(seerr.discover, cookie, "tv", voteCountGte=300)
        seen: set[tuple[str, int]] = set()

        def row(raw: dict) -> list[SearchResult]:
            return filters.not_seen(filters.without_noise(seerr_parse.parse_search(raw)), seen)

        sections = [
            ("trending", row(trending.result())),
            ("uitkijk", as_results(cinema_list.stored(db), states.result())[:SHELF]),
            ("new_in_jellyfin", newest.result()),
            ("popular_movies", row(movies.result())),
            ("popular_series", row(series.result())),
        ]
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE)
    background.add_task(match_later, seerr, cookie)
    background.add_task(warm, seerr, cookie)  # the titles for the list under the search box
    return render(
        request,
        "discover.html",
        username=device.user.username,
        sections=sections,
        genres=GENRES,
        active="discover",
    )


@router.get("/genre/{name}")
def genre_page(
    request: Request,
    name: str,
    page: int = 1,
    kind: str = "movie",
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    if name not in GENRES:
        return problem(request, device, 404, "bad_request")
    ids = dict(zip(("movie", "tv"), GENRES[name], strict=True))
    if ids.get(kind) is None:
        kind = "movie"
    page = min(max(page, 1), MAX_PAGE)
    try:
        section = "movies" if kind == "movie" else "tv"
        raw = seerr.discover(cookie, section, genre=ids[kind], page=page, voteCountGte=200)
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE)
    return render(
        request,
        "genre.html",
        username=device.user.username,
        genre=name,
        kind=kind,
        has_series=ids["tv"] is not None,
        results=filters.without_noise(seerr_parse.parse_search(raw)),
        page=page,
        has_next=page < min(seerr_parse.total_pages(raw), MAX_PAGE),
    )


@router.get("/search")
def search(
    request: Request,
    q: str = "",
    page: int = 1,
    kind: str = "all",
    hide: str = "",
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    kind, hide_available = filters.parse_kind(kind), filters.parse_flag(hide)

    def link(**change) -> str:
        """The address of this search with something changed."""
        want = {"q": q, "kind": kind, "hide": hide_available} | change
        return "/search?" + urlencode({k: "1" if v is True else v for k, v in want.items() if v})

    ctx = {"username": device.user.username, "kind": kind, "hide": hide_available, "link": link}
    query = inputs.clean_query(q)
    if query is None:
        return render(request, "search.html", query=q[:100], results=None, **ctx)
    try:
        page = min(max(page, 1), MAX_PAGE)
        raw = seerr.search(cookie, query, page)
        found = seerr_parse.parse_search(raw)
        guessed = False
        complete = False  # no further pages to offer
        if not found and page == 1:
            found = known(query)  # TMDB finds nothing for "chr"
            complete = bool(found)
        if not found and page == 1:
            for looser in filters.looser_queries(query):
                found = seerr_parse.parse_search(seerr.search(cookie, looser))
                if found:
                    guessed = True
                    break
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE)
    found = filters.filter_results(filters.dedupe_results(found), kind, hide_available)
    return render(
        request,
        "search.html",
        query=query,
        results=found,
        guessed=guessed,
        page=page,
        has_next=not (guessed or complete) and page < min(seerr_parse.total_pages(raw), MAX_PAGE),
        **ctx,
    )


def _newer(watcher: downloads.Watcher | None, req: MyRequest) -> MyRequest:
    """The request with its downloads as Radarr or Sonarr has them now, when we know."""
    found = watcher.entries(req.media_type, req.tmdb_id) if watcher else None
    return req if found is None else replace(req, downloads=found)


def _title_progress(raw: dict, tmdb_id: int, media_type: str, title: str, watcher):
    """The same status row as on the requests page, once Radarr or Sonarr has the title."""
    media = raw.get("mediaInfo") or {}
    if media.get("status") not in (3, 4):
        return None
    entries = tuple(media.get("downloadStatus") or ())
    req = _newer(watcher, MyRequest(0, tmdb_id, media_type, 2, media["status"], entries))
    if media["status"] == 4 and not req.downloads:
        return None
    row = labels.merge_rows([req], {tmdb_id: title})[0]
    asked = max((r.get("createdAt") or "" for r in media.get("requests") or ()), default=None)
    row = status.settle(row, asked, _DOWNLOADING, datetime.now(UTC))
    if watcher and row.label in ON_ITS_WAY:
        watcher.watch()
    return row


def _or_empty(call, *args) -> dict:
    """An extra of the page: when Seerr cannot give it, the page goes without."""
    try:
        return call(*args)
    except SeerrError:
        return {}


def _is_mine(req: dict, device: Device) -> bool:
    """An open request of this person."""
    owner = (req.get("requestedBy") or {}).get("id")
    return owner is not None and owner == device.user.seerr_user_id and req.get("status") in (1, 2)


def _in_dutch(details: Details, raw: dict) -> Details:
    """Description and genres in Dutch where they exist. The title stays as Jellyfin shows it."""
    dutch = seerr_parse.parse_details(raw, details.tmdb_id, details.media_type)
    if dutch is None or not dutch.overview:
        return details
    return replace(
        details,
        overview=dutch.overview,
        tagline=dutch.tagline,
        genres=dutch.genres or details.genres,
    )


@router.get("/title/{media_type}/{tmdb_id}")
def title_page(
    request: Request,
    media_type: str,
    tmdb_id: str,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    keys: Keys | None = Depends(get_keys),
    watcher: downloads.Watcher | None = Depends(get_watcher),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb, kind = inputs.parse_tmdb_id(tmdb_id), inputs.parse_media_type(media_type)
    if tmdb is None or kind is None:
        return problem(request, device, 400, "bad_request")
    try:
        with ThreadPoolExecutor(4) as pool:
            offered = pool.submit(quality.available, seerr, cookie, kind)
            main = pool.submit(seerr.media_details, cookie, tmdb, kind)
            similar = pool.submit(_or_empty, seerr.recommendations, cookie, tmdb, kind)
            if language(request) == "nl":
                dutch = pool.submit(_or_empty, seerr.media_details, cookie, tmdb, kind, "nl")
            else:
                dutch = None
        raw = main.result()
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE)
    details = seerr_parse.parse_details(raw, tmdb, kind)
    if details is None:
        return problem(request, device, UNAVAILABLE)
    if dutch:
        details = _in_dutch(details, dutch.result())
    numbers = seasons.available_seasons(raw) if kind == "tv" else []
    states = seasons.season_states(raw)
    asked = (raw.get("mediaInfo") or {}).get("requests") or [] if keys else []
    mine = [r["id"] for r in asked if _is_mine(r, device)]
    return render(
        request,
        "title.html",
        username=device.user.username,
        item=details,
        row=_title_progress(raw, tmdb, kind, details.title, watcher),
        seasons=numbers,
        states=states,
        missing=[n for n in numbers if n not in states],
        many=len(numbers) > MANY_SEASONS,
        # A series that is already there keeps its quality: Seerr does not change it.
        qualities=[] if states else offered.result(),
        my_request=max(mine, default=None),
        can_delete=keys is not None
        and device.user.is_admin
        and details.status in ("available", "partial"),
        soon=release.soon(raw, kind, date.today()),
        steps=downloads.history(db, kind, tmdb) if device.user.is_admin else [],
        zone=ZoneInfo(get_settings().timezone),
        similar=filters.without_noise(seerr_parse.parse_search(similar.result())),
    )


@router.post("/request")
def make_request(
    request: Request,
    tmdb_id: str = Form(""),
    media_type: str = Form(""),
    pick: str = Form(""),
    season: list[str] = Form([]),
    picture: str = Form(""),
    come_back: str = Form(""),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb = inputs.parse_tmdb_id(tmdb_id)
    kind = inputs.parse_media_type(media_type)
    if tmdb is None or kind is None:
        return problem(request, device, 400, "bad_request")
    target, back = "/requests?requested=1", f"/title/{kind}/{tmdb}"
    if come_back == "uitkijk":
        target, back = f"/uitkijk#film-{tmdb}", "/uitkijk"
    if kind == "tv" and filters.parse_flag(pick):
        # From the season page: never fall back to "all seasons" when nothing usable was ticked.
        chosen = seasons.parse_seasons(season)
        if chosen is None:
            return problem(request, device, 400, "pick_season", back)
        body = seasons.seasons_body(tmdb, chosen)
        target += "&seasons=" + ",".join(map(str, chosen))
    else:
        body = seerr_parse.request_body(tmdb, kind)
    if picture:
        offered = {q.name: q for q in quality.available(seerr, cookie, kind)}
        if picture not in offered:  # never quietly something else than what was chosen
            return problem(request, device, 409, "request_failed", back)
        if not offered[picture].standard:
            body["profileId"] = offered[picture].profile_id
    try:
        answer = seerr.post("/api/v1/request", cookie, json=body)
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrForbidden:
        return problem(request, device, 403, "quota", back)
    except SeerrError:
        return problem(request, device, UNAVAILABLE, "request_failed", back)
    if not answer.get(
        "id"
    ):  # Seerr answers 202 without a request when there is nothing left to ask for
        return problem(request, device, 409, "request_failed", back)
    card = known_card(seerr, cookie, kind, tmdb)
    asked = ", ".join(filter(None, (device.user.username, picture)))
    downloads.record(db, kind, tmdb, card.title if card else "", "requested", asked)
    db.commit()
    return RedirectResponse(target, status_code=303)
