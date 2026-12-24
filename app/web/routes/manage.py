"""Cancelling requests and deleting titles. These use keys that can do anything in Seerr, Radarr and
Sonarr, so each route first checks with the visitor's OWN Seerr session what this person may do."""

import logging
import threading
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.arr import ArrError
from app.clients.seerr import SeerrClient, SeerrError, SeerrMissing, SeerrSessionExpired
from app.db import get_db
from app.models import Device
from app.services import audit, devices, downloads, inputs, removal
from app.web.deps import Keys, get_keys, get_seerr, require_device
from app.web.page import render
from app.web.routes.media import UNAVAILABLE, known_card, problem, signed_out

router = APIRouter()
log = logging.getLogger("scopeo.manage")
ADMIN = 2  # Seerr's permission bit
RECHECK = (90, 120)  # seconds


class Refused(Exception):
    pass


class Gone(Exception):
    """The request does not exist any more, for example after going back to a page already answered."""


def _own_request(seerr: SeerrClient, cookie: str, device: Device, request_id: int) -> dict:
    """The request, only when this person made it."""
    try:
        raw = seerr.get(f"/api/v1/request/{request_id}", cookie)
    except SeerrMissing:
        raise Gone from None
    owner = (raw.get("requestedBy") or {}).get("id")
    if owner is None or owner != device.user.seerr_user_id:
        raise Refused
    return raw


def _is_admin(seerr: SeerrClient, cookie: str, device: Device) -> bool:
    if not device.user.is_admin:
        return False
    me = seerr.get("/api/v1/auth/me", cookie)
    return me.get("id") == device.user.seerr_user_id and bool((me.get("permissions") or 0) & ADMIN)


def _title(seerr: SeerrClient, cookie: str, tmdb: int, kind: str) -> tuple[str, dict]:
    raw = seerr.media_details(cookie, tmdb, kind)
    return seerr_parse.parse_title(raw, kind) or "", raw


@router.get("/requests/{request_id}/remove")
@router.post("/requests/{request_id}/remove")
def remove_request(
    request: Request,
    request_id: int,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    keys: Keys | None = Depends(get_keys),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    if keys is None:
        return problem(request, device, 404, "bad_request")
    try:
        mine = _own_request(seerr, cookie, device, request_id)
        media, kind = mine["media"], mine["type"]
        tmdb, ready = media["tmdbId"], media.get("status") == 5
        card = known_card(seerr, cookie, kind, tmdb)
        name = card.title if card else ""
        if request.method == "GET":
            return render(
                request,
                "confirm.html",
                username=device.user.username,
                what="remove" if ready else "cancel",
                title=name,
                series=kind == "tv",
                action=f"/requests/{request_id}/remove",
                back="/requests",
            )
        if not ready and mine.get("status") in (
            2,
            4,
        ):  # approved (or failed): it is with Radarr or Sonarr
            raw = keys.seerr.media_details("", tmdb, kind)
            requests = (raw.get("mediaInfo") or {}).get("requests") or []
            others = removal.still_wanted(requests, request_id)
            if kind == "tv":
                wanted = set().union(*map(removal.season_numbers, others))
                removal.stop_seasons(keys.sonarr, tmdb, removal.season_numbers(mine) - wanted)
            elif not others:
                removal.stop_movie(keys.radarr, tmdb)
        keys.seerr.request("DELETE", f"/api/v1/request/{request_id}", "")
    except SeerrSessionExpired:
        return signed_out(db, device)
    except Gone:
        return RedirectResponse("/requests", status_code=303)
    except Refused:
        return problem(request, device, 403, "bad_request", "/requests")
    except (SeerrError, ArrError) as exc:
        log.warning("removing request %s failed: %s", request_id, exc)
        return problem(request, device, UNAVAILABLE, "remove_failed", "/requests")
    audit.log(db, "request_removed", device.user.username, f"{kind} {tmdb} {name}")
    if not ready:
        downloads.record(db, kind, tmdb, name, "cancelled", device.user.username)
    db.commit()
    return RedirectResponse(
        "/requests?done=" + ("removed" if ready else "cancelled"), status_code=303
    )


def _forget_later(keys: Keys, tmdb: int, kind: str) -> None:
    """Seerr looks in Jellyfin every minute, and Jellyfin notices deleted files a minute late: Seerr can
    put the title back as "available". Take it out again when that happened."""
    for wait in RECHECK:
        time.sleep(wait)
        try:
            media = keys.seerr.media_details("", tmdb, kind).get("mediaInfo") or {}
            arr = keys.sonarr if kind == "tv" else keys.radarr
            if media.get("status") in (4, 5) and arr.find(tmdb) is None:
                keys.seerr.request("DELETE", f"/api/v1/media/{media['id']}", "")
        except (SeerrError, ArrError) as exc:
            log.warning("check after deleting %s %s failed: %s", kind, tmdb, exc)


@router.get("/title/{media_type}/{tmdb_id}/delete")
@router.post("/title/{media_type}/{tmdb_id}/delete")
def delete_title(
    request: Request,
    media_type: str,
    tmdb_id: str,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    keys: Keys | None = Depends(get_keys),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb, kind = inputs.parse_tmdb_id(tmdb_id), inputs.parse_media_type(media_type)
    if keys is None or tmdb is None or kind is None:
        return problem(request, device, 404, "bad_request")
    back = f"/title/{kind}/{tmdb}"
    try:
        if not _is_admin(seerr, cookie, device):
            raise Refused
        name, raw = _title(seerr, cookie, tmdb, kind)
        if request.method == "GET":
            return render(
                request,
                "confirm.html",
                username=device.user.username,
                what="delete",
                title=name,
                series=kind == "tv",
                action=back + "/delete",
                back=back,
            )
        if not removal.delete_title(keys.sonarr if kind == "tv" else keys.radarr, tmdb):
            return problem(request, device, 409, "delete_unknown", back)
        media = raw.get("mediaInfo") or {}
        if media.get("id"):
            keys.seerr.request("DELETE", f"/api/v1/media/{media['id']}", "")
    except SeerrSessionExpired:
        return signed_out(db, device)
    except Refused:
        return problem(request, device, 403, "bad_request", back)
    except (SeerrError, ArrError) as exc:
        log.warning("deleting %s %s failed: %s", kind, tmdb, exc)
        return problem(request, device, UNAVAILABLE, "remove_failed", back)
    audit.log(db, "title_deleted", device.user.username, f"{kind} {tmdb} {name}")
    downloads.record(db, kind, tmdb, name, "deleted", device.user.username)
    db.commit()
    threading.Thread(target=_forget_later, args=(keys, tmdb, kind), daemon=True).start()
    return RedirectResponse("/requests?done=deleted", status_code=303)
