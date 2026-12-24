"""What De Uitkijk is showing, to request with one tap."""

import contextlib

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrSessionExpired
from app.clients.types import SearchResult
from app.db import SessionLocal, get_db
from app.models import CinemaFilm, Device
from app.services import cinema_list, devices
from app.web.deps import get_seerr, require_device
from app.web.page import render

router = APIRouter()


def as_results(films: list[CinemaFilm], states: dict[int, str]) -> list[SearchResult]:
    """The films that were recognised, once each."""
    known = {f.tmdb_id: f for f in reversed(films) if f.tmdb_id}
    return [
        SearchResult(
            f.tmdb_id,
            "movie",
            f.film_title or f.title,
            f.film_year,
            "",
            f.poster_url,
            states.get(f.tmdb_id, "requestable"),
        )
        for f in reversed(known.values())
    ]


def movie_states(seerr: SeerrClient, cookie: str) -> dict[int, str]:
    """Which films are requested or in Jellyfin already."""
    return seerr_parse.movie_states(seerr.all_media(cookie))


def match_later(seerr: SeerrClient, cookie: str) -> None:
    """After a page was sent: recognise new films, so they are there on the next visit."""
    with SessionLocal() as db, contextlib.suppress(SeerrError):
        cinema_list.match(db, seerr, cookie)


@router.get("/uitkijk")
def uitkijk(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    name = device.user.username
    try:
        cinema_list.match(db, seerr, cookie)
        states = movie_states(seerr, cookie)
    except SeerrSessionExpired:
        devices.set_seerr_session(db, device, None)
        return RedirectResponse("/", status_code=303)
    except SeerrError:
        # Not 502 or 504: Cloudflare replaces those pages with its own.
        return render(request, "problem.html", 503, username=name, message="try_again", back=None)
    films = cinema_list.stored(db)
    return render(
        request,
        "uitkijk.html",
        username=name,
        films=as_results(films, states),
        unknown=[f for f in films if not f.tmdb_id],
        active="discover",
    )
