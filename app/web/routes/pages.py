from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import auth, devices, labels, present, texts
from app.services.errors import UserError
from app.web.deps import client_ip, get_seerr, require_device
from app.web.page import LANGUAGE_COOKIE, language, render

router = APIRouter()


@router.get("/")
def home(request: Request, device: Device = Depends(require_device)):
    if devices.seerr_cookie(device) is None:
        return render(request, "login.html", username=device.user.username, error=None)
    return RedirectResponse("/discover", status_code=303)


@router.post("/login")
def login(
    request: Request,
    password: str = Form(""),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    try:
        auth.login(db, get_settings(), seerr, device, password, client_ip(request))
    except UserError as exc:
        return render(
            request,
            "login.html",
            400,
            username=device.user.username,
            error=texts.translate_error(str(exc), language(request)),
        )
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(device: Device = Depends(require_device), db: Session = Depends(get_db)):
    auth.logout(db, device)
    return RedirectResponse("/", status_code=303)


@router.post("/language")
def choose_language(
    to: str = Form(""), back: str = Form("/"), _device: Device = Depends(require_device)
):
    # Only a path on this site: never "//other.site" or "/\\other.site".
    safe = back.startswith("/") and not back.startswith("//") and "\\" not in back
    answer = RedirectResponse(back if safe else "/", status_code=303)
    if to in texts.LANGS:
        answer.set_cookie(
            LANGUAGE_COOKIE,
            to,
            max_age=365 * 24 * 3600,
            httponly=True,
            samesite="lax",
            secure=get_settings().secure_cookies,
        )
    return answer


@router.get("/account")
def account(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    lang, now = language(request), datetime.now(UTC)
    try:
        raw = seerr.my_requests(cookie, device.user.seerr_user_id).get("results", [])
        rows = labels.merge_rows([seerr_parse.parse_request(r) for r in raw], {})
        summary = texts.translate_summary(present.summary_line(rows), lang)
    except SeerrError:
        summary = None  # the rest of the page does not need Seerr
    own = [
        {
            "name": present.device_name(d.label),
            "this": d.id == device.id,
            "seen": texts.translate_relative(
                present.relative_time(d.last_seen_at.isoformat(), now), lang
            ),
        }
        for d in devices.of_user(db, device.user_id)
    ]
    return render(
        request,
        "account.html",
        username=device.user.username,
        admin=device.user.is_admin,
        summary=summary,
        devices=own,
        active="account",
    )
