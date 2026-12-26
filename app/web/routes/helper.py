"""The film helper: the panel that grows out of the button on every page (static/helper.js). The browser only ever talks to Scopeo: this passes the question on to the helper's
service and turns what comes back into our own HTML. The service proposes, a tap of the person decides;
only films they asked to add are added at once (app/internal.py)."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing, suppress
from datetime import date
from functools import partial

import httpx
from fastapi import APIRouter, Depends, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from app.clients.seerr import SeerrClient, SeerrError, SeerrSessionExpired
from app.clients.types import SearchResult
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import audit, devices, downloads, helper, helper_films, inputs, texts
from app.services.helper import Conversation, conversations
from app.services.progress import eta_text, human_size
from app.web.deps import get_seerr, get_watcher, is_admin, require_device
from app.web.page import has_helper, language, templates
from app.web.routes.media import UNAVAILABLE, known_card, problem, signed_out

router = APIRouter()
log = logging.getLogger("scopeo.helper")
SILENCE = 30.0  # seconds; the service says something at least every 10
LONGEST_LINE = 100_000
SHOWN = 6  # posters under one answer
STOP_LOOK = 0.25  # seconds between two looks if the person pressed stop
NO_STEP = ("working", "waiting")  # a status that is not something the service is doing
# What the service can answer to a switch; anything else is "switch_failed".
SWITCH_ERRORS = (
    "copy_unknown",
    "too_often",
    "changed_meanwhile",
    "already_here",
    "same_copy",
    "refused",
    "no_answer",
)


def get_service() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(SILENCE, connect=5.0))


def get_switcher() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(90.0, connect=5.0))


def _about(text: str) -> tuple[str, int] | None:
    """ "movie-5" -> ("movie", 5)"""
    kind, _, tmdb = text.partition("-")
    found = inputs.parse_media_type(kind), inputs.parse_tmdb_id(tmdb)
    return found if all(found) else None


def _row(seerr, cookie: str, about: tuple[str, int], watcher) -> dict | None:
    def loading(kind, tmdb):
        return bool(watcher and watcher.entries(kind, tmdb))

    return helper_films.title(seerr, cookie, *about, None, loading)


@router.get("/helper")
def old_page(about: str = "", _device: Device = Depends(require_device)):
    """The helper was a page of its own until 2026-12-26. Someone may have kept the address."""
    title = _about(about)
    return RedirectResponse(f"/title/{title[0]}/{title[1]}" if title else "/", status_code=303)


@router.post("/helper/ask")
def ask(
    request: Request,
    text: str = Form(""),
    about: str = Form(""),
    conversation: str = Form(""),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    watcher: downloads.Watcher | None = Depends(get_watcher),
    service: httpx.AsyncClient = Depends(get_service),
):
    """Answers with events: conversation, status, alive, text, part (a piece of HTML), sources, and at the end
    done, stopped or error."""
    lang, text = language(request), text.strip()
    cookie = devices.seerr_cookie(device)
    device_id, user_id = device.id, device.user_id
    try:
        allowed = cookie and has_helper(request) and is_admin(seerr, cookie, device)
    except SeerrSessionExpired:
        allowed = False
    except SeerrError:
        return _events(_only_error("try_again", lang))
    if not allowed:
        return _events(_only_error("helper_refused", lang))
    if not text:
        return _events(_only_error("helper_empty", lang))
    title = _about(about)
    page = _row(seerr, cookie, title, watcher) if title else None
    talk_before = conversations.of(conversation, device_id)
    earlier = [t for t in talk_before.shown if t != title] if talk_before else []

    def loading(kind, tmdb):
        return bool(watcher and watcher.entries(kind, tmdb))

    named = helper_films.titles(seerr, cookie, [(*t, None) for t in earlier], loading)
    db.close()  # an answer takes a while: do not hold a connection for it
    try:
        talk = conversations.begin(conversation, device_id, user_id, text)
    except helper.Busy:
        return _events(_only_error("helper_busy", lang))
    if page:
        talk.titles.add(title)
    question = {"conversation": talk.id, "language": lang, "messages": talk.messages[:]}
    if page:
        question["page"] = _short(page)
    if named:  # so that "add those" means the films under the last answer
        question["named"] = [_short(row) for row in named]
    draw = Drawing(seerr, cookie, talk, lang, title)
    return _events(_answer(service, question, talk, draw, lang))


def _short(row: dict) -> dict:
    fields = ("media_type", "tmdb_id", "title", "year", "state")
    return {k: row[k] for k in fields} | {"title": row["title"][:200]}


def _events(lines: AsyncIterator[dict]) -> StreamingResponse:
    async def framed():
        async for event in lines:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    # As server-sent events: Cloudflare passes those on at once and holds other answers back.
    return StreamingResponse(framed(), media_type="text/event-stream")


async def _only_error(key: str, lang: str) -> AsyncIterator[dict]:
    yield {"type": "error", "text": texts.ui_text(key, lang)}


async def _lines(answer: httpx.Response, talk: Conversation) -> AsyncIterator[str]:
    """The lines of the service, until there are no more or the person pressed stop."""
    lines, waiting = answer.aiter_lines(), None
    try:
        while not talk.stopped:
            waiting = waiting or asyncio.ensure_future(anext(lines, None))
            if not (await asyncio.wait({waiting}, timeout=STOP_LOOK))[0]:
                continue
            line, waiting = waiting.result(), None
            if line is None:
                return
            yield line
    finally:
        if waiting:
            waiting.cancel()
            with suppress(asyncio.CancelledError, httpx.HTTPError):
                await waiting


async def _answer(service, question: dict, talk: Conversation, draw, lang) -> AsyncIterator[dict]:
    settings, said, ended = get_settings(), "", False
    yield {"type": "conversation", "id": talk.id}
    try:
        async with (
            service,
            service.stream(
                "POST",
                settings.helper_ask_url,
                json=question,
                headers={"Authorization": f"Bearer {settings.helper_ask_key}"},
            ) as answer,
            aclosing(_lines(answer, talk)) as lines,
        ):
            answer.raise_for_status()
            async for line in lines:
                event = _parse(line)
                kind = event.get("type")
                if kind in ("status", "text", "error"):
                    key = "delta" if kind == "text" else "text"
                    words = event.get(key)
                    if not isinstance(words, str):
                        continue
                    if kind == "text":
                        said += words
                    if kind == "status" and event.get("code") == "working":
                        yield {"type": "alive"}  # only keeps the connection open
                        continue
                    more = {"step": event.get("code") not in NO_STEP} if kind == "status" else {}
                    yield {"type": kind, "text": words[:4000]} | more
                    ended = kind == "error"
                elif kind == "done":
                    yield {"type": "done"}
                    ended = True
                elif kind == "sources":
                    items = [s for i in helper.items_of(event) if (s := helper.source_of(i))]
                    yield {"type": "sources", "items": items}
                elif html := await run_in_threadpool(draw.part, event):
                    yield {"type": "part", "html": html}
                if ended:
                    break
        if talk.stopped and not ended:
            yield {"type": "stopped"}
        elif not ended:
            yield {"type": "error", "text": texts.ui_text("helper_off", lang)}
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        log.warning("no answer from the helper: %s", type(exc).__name__)
        yield {"type": "error", "text": texts.ui_text("helper_off", lang)}
    finally:
        conversations.end(talk, said)


@router.post("/helper/stop")
def stop(conversation: str = Form(""), device: Device = Depends(require_device)):
    """The stop button. Leaving the site ends the answer as well, but this does not depend on what is in between."""
    conversations.stop(conversation, device.id)
    return Response(status_code=204)


def _parse(line: str) -> dict:
    if not line or len(line) > LONGEST_LINE:
        return {}
    try:
        event = json.loads(line)
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


class Drawing:
    """Turns facts, titles and proposals into HTML. Only titles the service got from us during this
    conversation are shown, with our own title, poster and state."""

    def __init__(self, seerr: SeerrClient, cookie: str, talk: Conversation, lang: str, about):
        self._seerr, self._cookie, self._talk, self._lang = seerr, cookie, talk, lang
        self._about = about  # the title the question is about: they know that one

    def part(self, event: dict) -> str | None:
        kind = event.get("type")
        if kind == "titles":
            found = [helper.title_of(i) for i in helper.items_of(event)]
            found = [
                t for t in dict.fromkeys(found) if t and t not in (self._about, *self._talk.added)
            ]
            cards = [c for t in found if (c := self._card(t))][:SHOWN]
            self._talk.shown = [(c.media_type, c.tmdb_id) for c in cards]
            # a series needs a season first, so that goes through its own page
            free = [c for c in cards if c.status == "requestable" and c.media_type == "movie"]
            return self._html("titles", cards=cards, free=len(free)) if cards else None
        title = helper.title_of(event)
        if title is None or title not in self._talk.titles:
            return None
        if kind == "added" and (number := self._talk.added.get(title)):
            card = self._card(title)
            return self._html("added", card=card, number=number) if card else None
        if kind == "facts" and event.get("kind") == "download":
            loads = [self._download(i) for i in helper.items_of(event)]
            return self._html("downloads", loads=loads) if loads else None
        if kind == "facts" and event.get("kind") == "copies":
            copies = [self._copy(title, i) for i in helper.items_of(event)]
            copies = [c for c in copies if c]
            return self._html("copies", copies=copies, title=title) if copies else None
        if kind == "proposal" and (card := self._card(title)):
            if event.get("action") == "request":
                if card.status != "requestable":
                    return None
                return self._html("request", card=card, seasons=self._seasons(event))
            if event.get("action") == "try_other_copy" and (copy := self._copy(title, event)):
                return self._html("switch", card=card, copy=copy, title=title)
        return None

    def _html(self, part: str, **ctx) -> str:
        page = templates.get_template("_helper_part.html")
        t = partial(texts.ui_text, lang=self._lang)
        return page.render(part=part, t=t, today=date.today(), **ctx)

    def _card(self, title: tuple[str, int]) -> SearchResult | None:
        if title not in self._talk.titles:
            return None
        known = known_card(self._seerr, self._cookie, *title)
        row = helper_films.title(self._seerr, self._cookie, *title, None, lambda *_: False)
        if known is None or row is None:
            return None
        status = {"here": "available", "requested": "processing"}.get(row["state"], "requestable")
        kind, tmdb = title
        return SearchResult(tmdb, kind, known.title, known.year, "", known.poster, status)

    def _seasons(self, event: dict) -> list[int]:
        got = event.get("seasons")
        good = isinstance(got, list) and all(type(n) is int and 0 < n < 1000 for n in got)
        return got[:60] if good else []

    def _download(self, item: dict) -> dict:
        d = helper.download_of(item)
        left = d["seconds_left"]
        clock = f"{left // 3600:02}:{left // 60 % 60:02}:{left % 60:02}" if left else None
        return d | {
            "text": texts.translate_bar(
                d["percent"],
                eta_text(clock) if clock else None,
                human_size(d["size"]) if d["size"] else None,
                human_size(d["speed"]) + "/s" if d["speed"] else None,
                self._lang,
            )
        }

    def _copy(self, title: tuple[str, int], item: dict) -> dict | None:
        copy = helper.copy_of(item)
        if copy is None:
            return None
        copy["size"] = human_size(copy["size"])
        about = f"{copy['quality']} {copy['size']}, {copy['sharers']} sharers"
        conversations.offer(self._talk, copy["copy_id"], *title, about)
        return copy


@router.post("/helper/switch")
def switch_copy(
    request: Request,
    copy_id: str = Form(""),
    media_type: str = Form(""),
    tmdb_id: str = Form(""),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
    service: httpx.Client = Depends(get_switcher),
):
    """Take another copy of a title. Only an administrator, and only a copy this device was just offered."""
    cookie = devices.seerr_cookie(device)
    if cookie is None:
        return RedirectResponse("/", status_code=303)
    tmdb, kind = inputs.parse_tmdb_id(tmdb_id), inputs.parse_media_type(media_type)
    if tmdb is None or kind is None:
        return problem(request, device, 400, "bad_request")
    back = f"/title/{kind}/{tmdb}"
    try:
        if not has_helper(request) or not is_admin(seerr, cookie, device):
            return problem(request, device, 403, "bad_request", back)
    except SeerrSessionExpired:
        return signed_out(db, device)
    except SeerrError:
        return problem(request, device, UNAVAILABLE, "try_again", back)
    about = conversations.offered(device.id, copy_id, kind, tmdb)
    if about is None:
        return problem(request, device, 409, "switch_copy_unknown", back)
    settings = get_settings()
    try:
        with service:
            answer = service.post(
                settings.helper_switch_url,
                json={"copy_id": copy_id, "media_type": kind, "tmdb_id": tmdb},
                headers={"Authorization": f"Bearer {settings.helper_switch_key}"},
            )
        code = "" if answer.status_code == 200 else _parse(answer.text).get("code")
    except httpx.HTTPError as exc:
        log.warning("switch %s %s: %s", kind, tmdb, type(exc).__name__)
        code = "no_answer"  # it may have worked all the same: the text says to look first
    if code != "":
        known = isinstance(code, str) and code in SWITCH_ERRORS
        return problem(request, device, 409, f"switch_{code if known else 'failed'}", back)
    card = known_card(seerr, cookie, kind, tmdb)
    name = card.title if card else ""
    audit.log(db, "copy_switched", device.user.username, f"{kind} {tmdb} {name}")
    downloads.record(db, kind, tmdb, name, "switched", f"{device.user.username}, {about}")
    db.commit()
    return RedirectResponse(back, status_code=303)
