"""Logging in on a device that already holds a valid cookie (human-owned, security code)."""

from sqlalchemy.orm import Session

from app.clients.seerr import SeerrAuthFailed, SeerrClient, SeerrError
from app.config import Settings
from app.models import Device
from app.services import audit, devices, ratelimit
from app.services.errors import UserError

WRONG = "Wrong username or password."


def login(
    db: Session, settings: Settings, seerr: SeerrClient, device: Device, password: str, ip: str
) -> None:
    """Check the password through Seerr for the username this device was invited as. The username is
    never taken from the form, so a device cannot be used to log in as someone else."""
    username = device.user.username
    ratelimit.check(db, "login_ip", ip, settings.login_failures_per_ip_10min, 10)
    ratelimit.check(db, "login_user", username.lower(), settings.login_failures_per_user_15min, 15)
    if not password or len(password) > 200:
        raise UserError(WRONG)
    try:
        user_json, cookie = seerr.login(username, password)
    except SeerrAuthFailed:
        ratelimit.record_failure(db, "login_ip", ip)
        ratelimit.record_failure(db, "login_user", username.lower())
        audit.log(db, "login_failed", username, "")
        db.commit()
        raise UserError(WRONG) from None
    except SeerrError:
        raise UserError("Seerr is not reachable right now. Try again later.") from None
    if (user_json.get("jellyfinUsername") or "").lower() != username.lower():
        audit.log(db, "login_mismatch", username, "")
        db.commit()
        raise UserError(WRONG)
    device.user.seerr_user_id = user_json.get("id")
    devices.set_seerr_session(db, device, cookie)
    audit.log(db, "login_ok", username, f"device={device.id}")
    db.commit()


def logout(db: Session, device: Device) -> None:
    devices.set_seerr_session(db, device, None)
    audit.log(db, "logout", device.user.username, f"device={device.id}")
    db.commit()
