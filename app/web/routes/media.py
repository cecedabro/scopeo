"""Search, request and "my requests" pages. All data comes from Seerr as the signed-in user."""

from datetime import UTC, datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrForbidden, SeerrSessionExpired
from app.db import get_db
from app.models import Device
from app.services import devices, filters, inputs, labels, present, seasons, texts
from app.web.deps import get_seerr, require_device
from app.web.page import language, render

router = APIRouter()
PER_PAGE = 8
_TITLES: dict[tuple[str, int], str] = {}  # (media_type, tmdb_id) -> title; titles never change


def _problem(request: Request, device: Device, status: int, message: str = "try_again"):
    return render(request, "problem.html", status, username=device.user.username, message=message)


def _signed_out(db: Session, device: Device) -> RedirectResponse:
    devices.set_seerr_session(db, device, None)
    return RedirectResponse("/", status_code=303)


def _title(seerr: SeerrClient, cookie: str, media_type: str, tmdb_id: int) -> str | None:
    key = (media_type, tmdb_id)
    if key not in _TITLES:
        try:
            title = seerr_parse.parse_title(
                seerr.media_details(cookie, tmdb_id, media_type), media_type
            )
        except SeerrError:
            return None
        if title:
            _TITLES[key] = title
    return _TITLES.get(key)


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
        titles = {}
        for req in mine:
            title = _title(seerr, cookie, req.media_type, req.tmdb_id)
            if title:
                titles[req.tmdb_id] = title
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
        summary=texts.translate_summary(present.summary_line(rows), lang),
        asked=asked,
        now=datetime.now(UTC).strftime("%H:%M"),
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


@router.get("/series/{tmdb_id}")
def choose_seasons(
    request: Request,
    tmdb_id: str,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb = inputs.parse_tmdb_id(tmdb_id)
    if tmdb is None:
        return _problem(request, device, 400, "bad_request")
    try:
        details = seerr.media_details(cookie, tmdb, "tv")
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _problem(request, device, 502)
    return render(
        request,
        "series.html",
        username=device.user.username,
        tmdb_id=tmdb,
        title=seerr_parse.parse_title(details, "tv"),
        seasons=seasons.available_seasons(details),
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
