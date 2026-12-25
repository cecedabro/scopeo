"""The door for the film helper's service: a second, small app on its own port (helper_port), which the public
address never reaches. It only answers with the key, and only about the conversation that is being answered
right now. It cannot change anything."""

import hmac
import logging
import threading
from datetime import date

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.clients.seerr import SeerrClient, SeerrError
from app.clients.seerr_parse import STATUSES
from app.config import get_settings
from app.db import SessionLocal
from app.models import Device
from app.services import cinema_list, devices, helper_films, inputs
from app.services.helper import Conversation, conversations
from app.web.deps import get_seerr, is_admin

log = logging.getLogger("scopeo.helper")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Asked(BaseModel):
    conversation: str = Field(max_length=64)


class Films(Asked):
    kind: str = Field(max_length=20)
    words: str = Field("", max_length=100)
    genre: str = Field("", max_length=40)
    media_type: str = Field("", max_length=10)
    tmdb_id: int = 0


class Mine(Asked):
    media_type: str = Field(max_length=10)
    tmdb_id: int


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
    if asked.kind not in ("new", "popular", "cinema", "search", "library"):
        raise HTTPException(422, "unknown kind")
    words = inputs.clean_query(asked.words) or ""
    if asked.kind == "search" and not words:
        return {"rows": []}
    cinema = []
    if asked.kind == "cinema":
        with SessionLocal() as db:
            cinema = [f.tmdb_id for f in cinema_list.stored(db) if f.tmdb_id]
        cinema = list(dict.fromkeys(cinema))
    rows = helper_films.find(
        seerr, cookie, asked.kind, words, asked.genre, cinema, _downloading, date.today()
    )
    return _answer(talk, rows)


@app.post("/internal/assistant/mine", dependencies=[Depends(with_key)])
def mine(asked: Mine, seerr: SeerrClient = Depends(get_seerr)) -> dict:
    """May this person see how the download of this title goes? An administrator may for every title
    (decided by the owner on 2026-12-25), and nobody else has the helper yet."""
    _, device, cookie = _who(asked)
    return {"mine": is_admin(seerr, cookie, device)}


class Door:
    """Runs this app next to the site, in the same process: they share the conversations."""

    def __init__(self, port: int):
        config = uvicorn.Config(app, host="0.0.0.0", port=port, access_log=False, log_config=None)
        self._server = uvicorn.Server(config)

    def open(self) -> None:
        threading.Thread(target=self._server.run, name="helper-door", daemon=True).start()

    def close(self) -> None:
        self._server.should_exit = True
