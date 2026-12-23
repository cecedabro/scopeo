"""The gate: everything without a valid device cookie gets the SAME locked page (human-owned).

One response for every failure (no cookie, wrong path, expired or used invite, scanner): same status,
same body, same headers. The only things that work without a cookie are `POST /_r` (redeem an invite
token) and, from inside the cluster only, `GET /healthz`.
"""

import base64
import hashlib
import json
import re
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import Response

from app.config import Settings, get_settings
from app.web.responses import APP_DIR

COOKIE = "scopeo_device"

# The locked page says the site is private and how to get in, and nothing about what is behind it.
# It is one fixed body for every path and every failure, so it reveals nothing about which of those
# happened. Its script does two things: it switches the words to Dutch for a Dutch browser, and, when
# the address carries an invite token after the `#`, removes the token from the address bar and posts
# it to /_r. The names BLANK_* are kept from when this page was empty.
_TEXT = {
    "en": {
        "locked": [
            "This page is private",
            "Not signed in? Ask C\u00e9dric for an invite link to get into Scopeo.",
            "Already got a link? Open it in the browser you want to use. Each link works once.",
        ],
        "busy": ["Signing you in\u2026", "One moment.", ""],
        "failed": [
            "This link doesn\u2019t work",
            "It was already used or has expired. Ask C\u00e9dric for a new one.",
            "",
        ],
    },
    "nl": {
        "locked": [
            "Deze pagina is priv\u00e9",
            "Niet ingelogd? Vraag C\u00e9dric om een uitnodigingslink voor Scopeo.",
            "Al een link gekregen? Open hem in de browser die je wilt gebruiken. "
            "Elke link werkt \u00e9\u00e9n keer.",
        ],
        "busy": ["Bezig met inloggen\u2026", "Een ogenblik.", ""],
        "failed": [
            "Deze link werkt niet",
            "Hij is al gebruikt of verlopen. Vraag C\u00e9dric om een nieuwe.",
            "",
        ],
    },
}
_SCRIPT = (
    "(function(){var T=" + json.dumps(_TEXT, separators=(",", ":")) + ";"
    'var l=/^nl/i.test(navigator.language||"")?"nl":"en";'
    "function show(k){document.documentElement.lang=l;"
    '["title","text","hint"].forEach(function(id,i){'
    "document.getElementById(id).textContent=T[l][k][i]})}"
    'show("locked");'
    "var h=location.hash.slice(1);"
    "if(!h)return;"
    'history.replaceState(null,"","/");'
    'if(h.length<20||h.length>100||/[^A-Za-z0-9_-]/.test(h)){show("failed");return}'
    'show("busy");'
    'fetch("/_r",{method:"POST",headers:{"Content-Type":"application/json"},'
    'body:JSON.stringify({t:h}),credentials:"same-origin"})'
    '.then(function(r){if(r.ok)location.replace("/");else show("failed")})'
    '.catch(function(){show("failed")})})()'
)
# The one stylesheet, carried inside the page because /static is behind the gate.
_STYLE = re.sub(
    r"/\*.*?\*/", "", (APP_DIR / "static" / "style.css").read_text(), flags=re.S
).strip()
_title, _text, _hint = _TEXT["en"]["locked"]
BLANK_BODY = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<meta name="robots" content="noindex"><meta name="color-scheme" content="dark">'
    '<meta name="apple-mobile-web-app-title" content="Scopeo">'
    '<link rel="icon" type="image/png" href="/static/icon.png">'
    '<link rel="apple-touch-icon" href="/static/icon.png">'
    f"<title>Scopeo</title><style>{_STYLE}</style></head><body>"
    '<main class="center"><div class="panel"><p class="brand">Scopeo</p>'
    f'<h1 id="title">{_title}</h1><p id="text">{_text}</p><p class="muted" id="hint">{_hint}</p>'
    f"</div></main><script>{_SCRIPT}</script></body></html>"
).encode()


def _csp_hash(source: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(source.encode()).digest()).decode() + "'"


BLANK_CSP = (
    f"default-src 'none'; script-src {_csp_hash(_SCRIPT)}; style-src {_csp_hash(_STYLE)}; "
    "connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)
PAGE_CSP = (
    "default-src 'self'; img-src 'self' data: https://image.tmdb.org; style-src 'self'; "
    "script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}


def blank() -> Response:
    return Response(
        BLANK_BODY,
        status_code=404,
        media_type="text/html",
        headers={**COMMON_HEADERS, "Content-Security-Policy": BLANK_CSP},
    )


def same_origin(request: Request, settings: Settings | None = None) -> bool:
    """CSRF guard for POSTs, on top of SameSite=Strict."""
    settings = settings or get_settings()
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return False
    origin = request.headers.get("origin")
    if origin and origin != "null":
        ours, theirs = urlparse(settings.base_url), urlparse(origin)
        return (theirs.scheme, theirs.netloc) == (ours.scheme, ours.netloc)
    return True


def from_inside_cluster(request: Request) -> bool:
    """The kubelet probes the pod directly; anything that came through the tunnel or Traefik carries
    forwarding headers."""
    h = request.headers
    return not any(
        k in h for k in ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded")
    )
