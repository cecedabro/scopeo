"""The FastAPI app (human-owned). Request flow: `guard` (CSRF, gate, headers) -> a route -> services."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import internal
from app.config import get_settings
from app.db import SessionLocal
from app.services import devices, helper
from app.services.downloads import Watcher
from app.web import gate
from app.web.deps import NoDevice, get_keys
from app.web.responses import APP_DIR, STATIC_VERSION
from app.web.routes import cinema, manage, media, pages, suggest
from app.web.routes import gate as gate_routes
from app.web.routes import helper as helper_routes

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s %(message)s")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    keys = get_keys()
    if keys:
        app.state.watcher = Watcher({"movie": keys.radarr, "tv": keys.sonarr}, SessionLocal)
        app.state.watcher.start()
    door = internal.Door(settings.helper_port) if helper.ready(settings) else None
    if door:
        internal.app.state.watcher = getattr(app.state, "watcher", None)
        door.open()
    yield
    if door:
        door.close()
    if keys:
        app.state.watcher.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(gate_routes.router)
app.include_router(pages.router)
app.include_router(media.router)
app.include_router(suggest.router)
app.include_router(cinema.router)
app.include_router(manage.router)
app.include_router(helper_routes.router)

# The icon is open because a phone may fetch it without the cookie when making a home screen icon.
# iPhones also look for it under two fixed names, and draw a letter themselves when it is not there.
ICONS = ("/static/icon.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png")
OPEN_PATHS = {("POST", "/_r"), ("GET", "/healthz")} | {
    (m, p) for m in ("GET", "HEAD") for p in ICONS
}


@app.api_route(ICONS[1], methods=["GET", "HEAD"])
@app.api_route(ICONS[2], methods=["GET", "HEAD"])
def icon():
    return FileResponse(APP_DIR / "static" / "icon.png")


@app.middleware("http")
async def guard(request: Request, call_next):
    """Anything without a valid device cookie, and every POST from another site, gets the blank page."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and not gate.same_origin(request):
        return gate.blank()
    if (request.method, request.url.path) not in OPEN_PATHS:
        with SessionLocal() as db:
            device = devices.find(db, request.cookies.get(gate.COOKIE, ""), settings)
        if device is None:
            return gate.blank()
        request.state.admin = device.user.is_admin
    response = await call_next(request)
    ours = request.query_params.get("v") == STATIC_VERSION
    if ours and request.url.path.startswith("/static/") and response.status_code == 200:
        # "private": in the visitor's browser, never at Cloudflare, or it would be served past the gate.
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    for key, value in gate.COMMON_HEADERS.items():
        response.headers.setdefault(key, value)
    response.headers.setdefault("Content-Security-Policy", gate.PAGE_CSP)
    return response


@app.exception_handler(NoDevice)
async def _no_device(request: Request, _exc):
    return gate.blank()


@app.exception_handler(404)
async def _not_found(request: Request, _exc):
    return gate.blank()
