"""Routes that work without a device cookie: redeem an invite, and the in-cluster health check."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services import invites, ratelimit
from app.services.errors import UserError
from app.web.deps import client_ip
from app.web.gate import COOKIE, blank, from_inside_cluster

router = APIRouter()


@router.get("/healthz")
def healthz(request: Request):
    if not from_inside_cluster(request):
        return blank()
    return PlainTextResponse("ok", headers={"Cache-Control": "no-store"})


@router.post("/_r")
async def redeem(request: Request, db: Session = Depends(get_db)):
    settings = get_settings()
    ip = client_ip(request)
    try:
        ratelimit.check(db, "redeem", ip, settings.redeem_failures_per_10min, 10)
        body = await request.json()
        token = body.get("t") if isinstance(body, dict) else None
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            raise UserError("bad")
    except Exception:  # bad JSON, too many attempts, bad shape: all look the same from outside
        ratelimit.record_failure(db, "redeem", ip)
        return blank()
    result = invites.redeem(db, token, request.headers.get("user-agent", ""))
    if result is None:
        ratelimit.record_failure(db, "redeem", ip)
        return blank()
    _user, device_token = result
    response = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        COOKIE,
        device_token,
        max_age=settings.device_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )
    return response
