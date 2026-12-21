from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.clients.seerr import SeerrClient
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import auth, devices
from app.services.errors import UserError
from app.web.deps import client_ip, get_seerr, require_device
from app.web.responses import TEMPLATES_DIR

router = APIRouter()
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _page(request: Request, name: str, status: int = 200, **ctx):
    return templates.TemplateResponse(request, name, ctx, status_code=status)


@router.get("/")
def home(request: Request, device: Device = Depends(require_device)):
    if devices.seerr_cookie(device) is None:
        return _page(request, "login.html", username=device.user.username, error=None)
    return _page(request, "home.html", username=device.user.username)


@router.post("/login")
def login(
    request: Request,
    password: str = Form(""),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
    seerr: SeerrClient = Depends(get_seerr),
):
    try:
        auth.login(db, get_settings(), seerr, device, password, client_ip(request))
    except UserError as exc:
        return _page(request, "login.html", 400, username=device.user.username, error=str(exc))
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(device: Device = Depends(require_device), db: Session = Depends(get_db)):
    auth.logout(db, device)
    return RedirectResponse("/", status_code=303)
