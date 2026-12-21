"""The gate: everything without a valid device cookie gets the SAME blank page (human-owned).

One response for every failure (no cookie, wrong path, expired or used invite, scanner): same status,
same body, same headers. The only things that work without a cookie are `POST /_r` (redeem an invite
token) and, from inside the cluster only, `GET /healthz`.
"""

import base64
import hashlib
from urllib.parse import urlparse

from fastapi import Request
from fastapi.responses import Response

from app.config import Settings, get_settings

COOKIE = "scopeo_device"

# The blank page carries one tiny script. It does nothing unless the address has an invite token after
# the `#`: then it removes the token from the address bar and posts it to /_r. The same page is sent
# for every path, so it reveals nothing; a real invite link looks like any other address.
_SCRIPT = (
    "(function(){var h=location.hash.slice(1);"
    "if(h.length<20||h.length>100||/[^A-Za-z0-9_-]/.test(h))return;"
    'history.replaceState(null,"","/");'
    'fetch("/_r",{method:"POST",headers:{"Content-Type":"application/json"},'
    'body:JSON.stringify({t:h}),credentials:"same-origin"})'
    '.then(function(r){if(r.ok)location.replace("/")})})()'
)
BLANK_BODY = (
    f'<!doctype html><meta charset="utf-8"><title></title><script>{_SCRIPT}</script>'.encode()
)
_HASH = hashlib.sha256(_SCRIPT.encode()).digest()


BLANK_CSP = (
    f"default-src 'none'; script-src 'sha256-{base64.b64encode(_HASH).decode()}'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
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
