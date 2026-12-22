from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.clients.seerr import SeerrClient
from app.config import get_settings
from app.db import get_db
from app.models import Device
from app.services import auth, devices, texts
from app.services.errors import UserError
from app.web.deps import client_ip, get_seerr, require_device
from app.web.page import language, render

router = APIRouter()


@router.get("/")
def home(request: Request, device: Device = Depends(require_device)):
    if devices.seerr_cookie(device) is None:
        return render(request, "login.html", username=device.user.username, error=None)
    return RedirectResponse("/discover", status_code=303)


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
        return render(
            request,
            "login.html",
            400,
            username=device.user.username,
            error=texts.translate_error(str(exc), language(request)),
        )
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(device: Device = Depends(require_device), db: Session = Depends(get_db)):
    auth.logout(db, device)
    return RedirectResponse("/", status_code=303)
