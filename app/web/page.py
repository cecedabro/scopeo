"""Rendering of pages in the visitor's language (English, or Dutch when the browser asks for it)."""

from datetime import date
from functools import partial

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.services import present, texts
from app.web.responses import TEMPLATES_DIR

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals.update(
    badge_class=present.badge_class,
    label_hint=present.label_hint,
    result_action=present.result_action,
)


def language(request: Request) -> str:
    return texts.pick_language(request.headers.get("accept-language"))


def render(request: Request, name: str, status: int = 200, **ctx):
    lang = language(request)
    ctx.update(
        lang=lang,
        t=partial(texts.ui_text, lang=lang),
        soon_text=partial(texts.soon_text, lang=lang),
        today=date.today(),
        tr_label=partial(texts.translate_label, lang=lang),
        tr_action=partial(texts.translate_action, lang=lang),
        tr_note=partial(texts.translate_note, lang=lang),
        tr_bar=partial(texts.translate_bar, lang=lang),
    )
    return templates.TemplateResponse(request, name, ctx, status_code=status)
