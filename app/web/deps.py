from typing import NamedTuple

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.clients.arr import ArrClient
from app.clients.seerr import SeerrAdmin, SeerrClient
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import devices
from app.services.downloads import Watcher
from app.web.gate import COOKIE

ADMIN = 2  # Seerr's permission bit


class NoDevice(Exception):
    """Raised when a request has no valid device cookie (the gate normally stops these first)."""


def get_seerr() -> SeerrClient:
    return SeerrClient(get_settings().seerr_url)


class Keys(NamedTuple):
    """The clients that can stop and delete things."""

    seerr: SeerrAdmin
    radarr: ArrClient
    sonarr: ArrClient


def get_keys() -> Keys | None:
    s = get_settings()
    if not (s.seerr_api_key and s.radarr_api_key and s.sonarr_api_key):
        return None
    return Keys(
        SeerrAdmin(s.seerr_url, s.seerr_api_key),
        ArrClient(s.radarr_url, s.radarr_api_key, "movie"),
        ArrClient(s.sonarr_url, s.sonarr_api_key, "series"),
    )


def get_watcher(request: Request) -> Watcher | None:
    """What is being downloaded, or None without the keys of Radarr and Sonarr."""
    return getattr(request.app.state, "watcher", None)


def is_admin(seerr: SeerrClient, cookie: str, device: Device) -> bool:
    """An administrator here and, right now, in Seerr too."""
    if not device.user.is_admin:
        return False
    me = seerr.get("/api/v1/auth/me", cookie)
    return me.get("id") == device.user.seerr_user_id and bool((me.get("permissions") or 0) & ADMIN)


def require_device(request: Request, db: Session = Depends(get_db)) -> Device:
    device = devices.find(db, request.cookies.get(COOKIE, ""), get_settings())
    if device is None:
        raise NoDevice
    devices.touch(db, device)
    return device


def client_ip(request: Request) -> str:
    """The address rate limits count against. Cloudflare sets CF-Connecting-IP itself and overwrites
    whatever a visitor sends; X-Forwarded-For is not used because its first value is the visitor's own
    claim. Only cloudflared may reach the pod (NetworkPolicy), else this header could be faked too."""
    from_tunnel = request.headers.get("cf-connecting-ip", "").strip()
    if from_tunnel:
        return from_tunnel[:64]
    return request.client.host if request.client else "unknown"
