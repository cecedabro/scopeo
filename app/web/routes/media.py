"""Search, request and "my requests" pages. All data comes from Seerr as the signed-in user."""

from datetime import UTC, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrForbidden, SeerrSessionExpired
from app.db import get_db
from app.models import Device
from app.services import devices, inputs, labels, present
from app.web.deps import get_seerr, require_device
from app.web.responses import TEMPLATES_DIR

router = APIRouter()
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals.update(
    badge_class=present.badge_class, result_action=present.result_action, bar_text=present.bar_text
)
PER_PAGE = 8
_TITLES: dict[tuple[str, int], str] = {}  # (media_type, tmdb_id) -> title; titles never change


def _page(request: Request, name: str, status: int = 200, **ctx):
    return templates.TemplateResponse(request, name, ctx, status_code=status)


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
        return _page(request, "problem.html", 502, username=device.user.username)
    rows = labels.merge_rows(mine, titles)
    return _page(
        request,
        "requests.html",
        username=device.user.username,
        rows=rows,
        summary=present.summary_line(rows),
        requested=request.query_params.get("requested") == "1",
        now=datetime.now(UTC).strftime("%H:%M"),
    )


@router.get("/search")
def search(
    request: Request,
    q: str = "",
    page: int = 1,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    query = inputs.clean_query(q)
    if query is None:
        return _page(
            request, "search.html", username=device.user.username, query=q[:100], results=None
        )
    try:
        found = seerr_parse.parse_search(seerr.search(cookie, query))
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrError:
        return _page(request, "problem.html", 502, username=device.user.username)
    shown, has_prev, has_next = present.page_slice(found, page, PER_PAGE)
    return _page(
        request,
        "search.html",
        username=device.user.username,
        query=query,
        qs=quote(query),
        results=shown,
        page=max(page, 1),
        has_prev=has_prev,
        has_next=has_next,
    )


@router.post("/request")
def make_request(
    request: Request,
    tmdb_id: str = Form(""),
    media_type: str = Form(""),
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
        return _page(
            request,
            "problem.html",
            400,
            username=device.user.username,
            message="That request did not look right. Please search again.",
        )
    try:
        seerr.post("/api/v1/request", cookie, json=seerr_parse.request_body(tmdb, kind))
    except SeerrSessionExpired:
        return _signed_out(db, device)
    except SeerrForbidden:
        return _page(
            request,
            "problem.html",
            403,
            username=device.user.username,
            message="Seerr says no. You may have used up your requests for now.",
        )
    except SeerrError:
        return _page(
            request,
            "problem.html",
            502,
            username=device.user.username,
            message="Could not send the request. It may already exist. Check your requests.",
        )
    return RedirectResponse("/requests?requested=1", status_code=303)
