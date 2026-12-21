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
    return request.client.host if request.client else "unknown"
