from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.clients.seerr import SeerrClient
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import devices
from app.web.gate import COOKIE


class NoDevice(Exception):
    """Raised when a request has no valid device cookie (the gate normally stops these first)."""


def get_seerr() -> SeerrClient:
    return SeerrClient(get_settings().seerr_url)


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
