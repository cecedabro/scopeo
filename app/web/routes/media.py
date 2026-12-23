"""Search, request and "my requests" pages. All data comes from Seerr as the signed-in user."""

from dataclasses import replace
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrForbidden, SeerrSessionExpired
from app.clients.types import Details, MyRequest
from app.db import get_db
from app.models import Device
from app.services import devices, filters, inputs, labels, present, seasons, texts
from app.web.deps import get_seerr, require_device
from app.web.page import language, render

router = APIRouter()
PER_PAGE = 20
# (media_type, tmdb_id) -> (title, poster); these practically never change
_CARDS: dict[tuple[str, int], tuple[str, str | None]] = {}
SECTIONS = (("trending", "trending"), ("popular_movies", "movies"), ("popular_series", "tv"))


def _problem(request: Request, device: Device, status: int, message: str = "try_again"):
    return render(request, "problem.html", status, username=device.user.username, message=message)


def _signed_out(db: Session, device: Device) -> RedirectResponse:
    devices.set_seerr_session(db, device, None)
    return RedirectResponse("/", status_code=303)


def _card(seerr: SeerrClient, cookie: str, media_type: str, tmdb_id: int):
    """Title and poster for one request, or None when Seerr cannot say."""
    key = (media_type, tmdb_id)
    if key not in _CARDS:
        try:
            details = seerr_parse.parse_details(
                seerr.media_details(cookie, tmdb_id, media_type), tmdb_id, media_type
            )
        except SeerrError:
            return None
        if details:
            _CARDS[key] = (details.title, details.poster_url)
    return _CARDS.get(key)


@router.get("/requests")
def my_requests(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    try:
        raw = seerr.my_requests(cookie, device.user.seerr_user_id)
        mine = [seerr_parse.parse_request(r) for r in raw.get("results", [])]
        titles, posters = {}, {}
        for req in mine:
            card = _card(seerr, cookie, req.media_type, req.tmdb_id)
            if card:
                titles[req.tmdb_id] = card[0]
                posters[(req.media_type, req.tmdb_id)] = card[1]
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _problem(request, device, 502)
    rows = labels.merge_rows(mine, titles)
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
        posters=posters,
        active="requests",
        summary=texts.translate_summary(present.summary_line(rows), lang),
        asked=asked,
    )


@router.get("/discover")
def discover(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    try:
        sections = [
            (name, seerr_parse.parse_search(seerr.discover(cookie, path)))
            for name, path in SECTIONS
        ]
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _problem(request, device, 502)
    return render(
        request,
        "discover.html",
        username=device.user.username,
        sections=sections,
        active="discover",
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
    ctx = {"username": device.user.username, "kind": kind, "hide": hide_available}
    query = inputs.clean_query(q)
    if query is None:
        return render(request, "search.html", query=q[:100], results=None, **ctx)
    try:
        found = seerr_parse.parse_search(seerr.search(cookie, query))
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _problem(request, device, 502)
    found = filters.filter_results(filters.dedupe_results(found), kind, hide_available)
    shown, has_prev, has_next = present.page_slice(found, page, PER_PAGE)
    link = {"q": query, "kind": kind} | ({"hide": "1"} if hide_available else {})
    return render(
        request,
        "search.html",
        query=query,
        qs=urlencode(link),
        results=shown,
        page=max(page, 1),
        has_prev=has_prev,
        has_next=has_next,
        **ctx,
    )


def _title_progress(raw: dict, tmdb_id: int, media_type: str, title: str):
    """The same status row as on the requests page, once Radarr or Sonarr has the title."""
    media = raw.get("mediaInfo") or {}
    if media.get("status") not in (3, 4):
        return None
    downloads = tuple(media.get("downloadStatus") or ())
    if media["status"] == 4 and not downloads:
        return None
    req = MyRequest(0, tmdb_id, media_type, 2, media["status"], downloads)
    return labels.merge_rows([req], {tmdb_id: title})[0]


def _in_dutch(seerr: SeerrClient, cookie: str, details: Details) -> Details:
    """Description and genres in Dutch where they exist. The title stays as Jellyfin shows it."""
    try:
        raw = seerr.media_details(cookie, details.tmdb_id, details.media_type, "nl")
    except SeerrError:
        return details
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
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb, kind = inputs.parse_tmdb_id(tmdb_id), inputs.parse_media_type(media_type)
    if tmdb is None or kind is None:
        return _problem(request, device, 400, "bad_request")
    try:
        raw = seerr.media_details(cookie, tmdb, kind)
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _problem(request, device, 502)
    details = seerr_parse.parse_details(raw, tmdb, kind)
    if details is None:
        return _problem(request, device, 502)
    if language(request) == "nl":
        details = _in_dutch(seerr, cookie, details)
    return render(
        request,
        "title.html",
        username=device.user.username,
        item=details,
        row=_title_progress(raw, tmdb, kind, details.title),
        seasons=seasons.available_seasons(raw) if kind == "tv" else [],
    )


@router.post("/request")
def make_request(
    request: Request,
    tmdb_id: str = Form(""),
    media_type: str = Form(""),
    pick: str = Form(""),
    season: list[str] = Form([]),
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
        return _problem(request, device, 400, "bad_request")
    target = "/requests?requested=1"
    if kind == "tv" and filters.parse_flag(pick):
        # From the season page: never fall back to "all seasons" when nothing usable was ticked.
        chosen = seasons.parse_seasons(season)
        if chosen is None:
            return _problem(request, device, 400, "pick_season")
        body = seasons.seasons_body(tmdb, chosen)
        target += "&seasons=" + ",".join(map(str, chosen))
    else:
        body = seerr_parse.request_body(tmdb, kind)
    try:
        answer = seerr.post("/api/v1/request", cookie, json=body)
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrForbidden:
        return _problem(request, device, 403, "quota")
    except SeerrError:
        return _problem(request, device, 502, "request_failed")
    if not answer.get(
        "id"
    ):  # Seerr answers 202 without a request when there is nothing left to ask for
        return _problem(request, device, 409, "request_failed")
    return RedirectResponse(target, status_code=303)
