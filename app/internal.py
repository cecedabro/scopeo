"""The door for the film helper's service: a second, small app on its own port (helper_port), which the public
address never reaches. It only answers with the key, and only about the conversation that is being answered
right now. The one thing it can change: put a title in the requests of the person who is asking, as that person,
a few for each question, and only a title that it got from us in that conversation."""

import hmac
import logging
import threading
from datetime import date

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.clients.seerr import SeerrClient, SeerrError, SeerrForbidden
from app.clients.seerr_parse import STATUSES
from app.config import get_settings
from app.db import SessionLocal
from app.models import Device
from app.services import cinema_list, devices, helper_adds, helper_films, inputs
from app.services.helper import ADDS, Conversation, conversations
from app.web.deps import get_seerr, is_admin

log = logging.getLogger("scopeo.helper")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Asked(BaseModel):
    conversation: str = Field(max_length=64)


class Films(Asked):
    kind: str = Field(max_length=20)
    words: str = Field("", max_length=100)
    genre: str = Field("", max_length=40)
    language: str = Field("", max_length=20)  # in English, such as "french"
    from_year: int = Field(0, ge=0, le=2100)
    to_year: int = Field(0, ge=0, le=2100)
    only: str = Field("", max_length=5)
    media_type: str = Field("", max_length=10)
    tmdb_id: int = 0


class Mine(Asked):
    media_type: str = Field(max_length=10)
    tmdb_id: int


class Add(Mine):
    season: int = Field(0, ge=0, le=99)


def with_key(authorization: str = Header("")) -> None:
    key = get_settings().helper_lookup_key
    if len(key) < 32 or not hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
        raise HTTPException(403, "no")


def _who(asked: Asked) -> tuple[Conversation, Device, str]:
    """The conversation, and the person in it with their own Seerr session."""
    talk = conversations.answering(asked.conversation)
    if talk is None:
        raise HTTPException(404, "no such conversation")
    with SessionLocal() as db:
        device = db.get(Device, talk.device_id)
        ok = device and not device.revoked_at and device.user.is_active and device.user.is_admin
        cookie = devices.seerr_cookie(device) if ok else None
    if cookie is None:
        raise HTTPException(404, "no such conversation")
    return talk, device, cookie


def _downloading(kind: str, tmdb: int) -> bool:
    watcher = getattr(app.state, "watcher", None)
    return bool(watcher and watcher.entries(kind, tmdb))


def _answer(talk: Conversation, rows: list[dict]) -> dict:
    talk.titles.update((r["media_type"], r["tmdb_id"]) for r in rows)
    return {"rows": rows}


@app.exception_handler(SeerrError)
def _seerr_failed(_request, exc):
    log.warning("look-up failed: %s", exc)
    return JSONResponse({"detail": "not now"}, 503)


@app.post("/internal/assistant/requests", dependencies=[Depends(with_key)])
def requests(asked: Asked, seerr: SeerrClient = Depends(get_seerr)) -> dict:
    talk, device, cookie = _who(asked)
    raw = seerr.my_requests(cookie, device.user.seerr_user_id).get("results", [])
    wanted = {}
    for r in raw:
        media = r.get("media") or {}
        status = STATUSES.get(media.get("status"), "pending")
        if media.get("tmdbId") and r.get("status") != 3:  # 3: declined
            wanted[(r["type"], media["tmdbId"])] = status
    # What is still on its way first: that is what people ask about.
    order = sorted(wanted.items(), key=lambda w: w[1] == "available")[: helper_films.ROWS]
    rows = helper_films.titles(seerr, cookie, [(*k, s) for k, s in order], _downloading)
    return _answer(talk, rows)


@app.post("/internal/assistant/films", dependencies=[Depends(with_key)])
def films(asked: Films, seerr: SeerrClient = Depends(get_seerr)) -> dict:
    talk, _, cookie = _who(asked)
    if asked.kind == "similar":
        kind = inputs.parse_media_type(asked.media_type)
        if kind is None or asked.tmdb_id < 1:
            raise HTTPException(422, "which title?")
        rows = helper_films.similar(seerr, cookie, kind, asked.tmdb_id, _downloading)
        return _answer(talk, rows)
    if asked.kind not in ("new", "popular", "best", "cinema", "search", "library"):
        raise HTTPException(422, "unknown kind")
    if asked.language and asked.language not in helper_films.LANGUAGES:
        raise HTTPException(422, "unknown language")
    words = inputs.clean_query(asked.words) or ""
    if asked.kind == "search" and not words:
        return {"rows": []}
    cinema = []
    if asked.kind == "cinema":
        with SessionLocal() as db:
            cinema = [f.tmdb_id for f in cinema_list.stored(db) if f.tmdb_id]
        cinema = list(dict.fromkeys(cinema))
    wish = helper_films.Wish(
        words,
        asked.genre,
        helper_films.LANGUAGES.get(asked.language, ""),
        asked.from_year,
        asked.to_year,
        inputs.parse_media_type(asked.only) or "",
    )
    rows = helper_films.find(seerr, cookie, asked.kind, wish, cinema, _downloading, date.today())
    return _answer(talk, rows)


@app.post("/internal/assistant/mine", dependencies=[Depends(with_key)])
def mine(asked: Mine, seerr: SeerrClient = Depends(get_seerr)) -> dict:
    """May this person see how the download of this title goes? An administrator may for every title
    (decided by the owner on 2026-12-25), and nobody else has the helper yet."""
    _, device, cookie = _who(asked)
    return {"mine": is_admin(seerr, cookie, device)}


@app.post("/internal/assistant/add", dependencies=[Depends(with_key)])
def add(asked: Add, seerr: SeerrClient = Depends(get_seerr)) -> dict:
    """Put a title in the person's requests. The answer is a code; "added" only when Seerr really took it.

    The service calls this only when the person's own words asked for it. Here we make sure that it stays small
    and can be undone: a title of this conversation, at most ADDS for a question, never after stop."""
    talk, device, cookie = _who(asked)
    title = (asked.media_type, asked.tmdb_id)
    if title not in talk.titles or talk.stopped:
        return {"code": "unknown_film"}
    if title in talk.added:
        return {"code": "already_requested"}
    if len(talk.added) >= ADDS:
        return {"code": "add_enough"}
    if title[0] == "tv" and not asked.season:
        return {"code": "which_season"}
    row = helper_films.title(seerr, cookie, *title, None, _downloading)
    if row is None:
        return {"code": "no_answer"}
    if title[0] == "movie" and row["state"] != "none":
        return {"code": "already_here" if row["state"] == "here" else "already_requested"}
    try:
        number = helper_adds.add(seerr, cookie, device, *title, row["title"], asked.season)
    except SeerrForbidden:
        return {"code": "not_allowed"}
    if not number:
        return {"code": "already_requested"}
    talk.added[title] = number
    return {"code": "added"}


class Door:
    """Runs this app next to the site, in the same process: they share the conversations."""

    def __init__(self, port: int):
        config = uvicorn.Config(app, host="0.0.0.0", port=port, access_log=False, log_config=None)
        self._server = uvicorn.Server(config)

    def open(self) -> None:
        threading.Thread(target=self._server.run, name="helper-door", daemon=True).start()

    def close(self) -> None:
        self._server.should_exit = True
