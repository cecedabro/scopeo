"""Rendering of pages in the visitor's language (English, or Dutch when the browser asks for it)."""

from datetime import date
from functools import partial

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.services import helper, present, texts
from app.web.responses import STATIC_VERSION, TEMPLATES_DIR

LANGUAGE_COOKIE = "scopeo_language"  # set by the flag at the top; else the browser decides
LANGUAGES = (("nl", "nl", "Nederlands"), ("en", "gb", "English"))  # code, flag, name

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals.update(
    static=lambda name: f"/static/{name}?v={STATIC_VERSION}",
    badge_class=present.badge_class,
    label_hint=present.label_hint,
    phase=present.phase,
    result_action=present.result_action,
)


def language(request: Request) -> str:
    chosen = request.cookies.get(LANGUAGE_COOKIE)
    if chosen in texts.LANGS:
        return chosen
    return texts.pick_language(request.headers.get("accept-language"))


def _here(request: Request) -> str:
    """Where the language switch comes back to."""
    if request.method != "GET":
        return "/discover"
    return request.url.path + (f"?{request.url.query}" if request.url.query else "")


def has_helper(request: Request) -> bool:
    """The film helper is only for administrators (decided on 2026-12-25)."""
    return getattr(request.state, "admin", False) and helper.ready(get_settings())


def render(request: Request, name: str, status: int = 200, **ctx):
    lang = language(request)
    ctx.update(
        lang=lang,
        t=partial(texts.ui_text, lang=lang),
        soon_text=partial(texts.soon_text, lang=lang),
        today=date.today(),
        languages=LANGUAGES,
        here=_here(request),
        has_helper=has_helper(request),
        tr_label=partial(texts.translate_label, lang=lang),
        tr_action=partial(texts.translate_action, lang=lang),
        tr_note=partial(texts.translate_note, lang=lang),
        tr_bar=partial(texts.translate_bar, lang=lang),
    )
    return templates.TemplateResponse(request, name, ctx, status_code=status)
