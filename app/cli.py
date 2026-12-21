"""Admin commands, run in the pod: `kubectl -n scopeo exec deploy/scopeo -- python -m app.cli <command>`.
This is the only way to create invites, users and to revoke devices (there is no admin page on the
public hostname)."""

import argparse
import sys
import time

from sqlalchemy import select, text

from app.config import get_settings
from app.db import SessionLocal, engine
from app.models import AuditEvent, Device, Invite, User
from app.services import devices, invites
from app.services.errors import UserError


def cmd_wait_for_db(args) -> int:
    deadline = time.time() + args.seconds
    while True:
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return 0
        except Exception:
            if time.time() > deadline:
                print("database not reachable", file=sys.stderr)
                return 1
            time.sleep(2)


def cmd_invite_create(args) -> int:
    settings = get_settings()
    with SessionLocal() as db:
        try:
            invite, raw = invites.create(db, settings, args.username, args.hours, args.admin)
        except UserError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(
        f"Invite #{invite.id} for {invite.username}, valid until {invite.expires_at:%Y-%m-%d %H:%M} UTC, "
        "single use. Send this link; it is shown only once:"
    )
    print(invites.link(settings, raw))
    return 0


def cmd_invite_list(_args) -> int:
    with SessionLocal() as db:
        for i in db.scalars(select(Invite).order_by(Invite.id.desc()).limit(30)):
            state = (
                "revoked"
                if i.revoked_at
                else "used"
                if i.used_at
                else f"open until {i.expires_at:%Y-%m-%d %H:%M}"
            )
            print(f"#{i.id:<4} {i.username:<20} {state}")
    return 0


def cmd_invite_revoke(args) -> int:
    with SessionLocal() as db:
        ok = invites.revoke(db, args.id)
    print("revoked" if ok else "nothing to revoke (unknown, used or already revoked)")
    return 0 if ok else 1


def cmd_device_list(args) -> int:
    with SessionLocal() as db:
        q = select(Device, User).join(User).order_by(Device.id.desc())
        if args.username:
            q = q.where(User.username.ilike(args.username))
        for d, u in db.execute(q.limit(50)):
            state = (
                "revoked" if d.revoked_at else ("signed in" if d.seerr_session else "no login yet")
            )
            print(
                f"#{d.id:<4} {u.username:<20} {state:<14} last seen {d.last_seen_at:%Y-%m-%d %H:%M}  {d.label[:50]}"
            )
    return 0


def cmd_device_revoke(args) -> int:
    with SessionLocal() as db:
        ok = devices.revoke(db, args.id)
    print("revoked" if ok else "nothing to revoke")
    return 0 if ok else 1


def cmd_user_list(_args) -> int:
    with SessionLocal() as db:
        for u in db.scalars(select(User).order_by(User.id)):
            print(
                f"#{u.id:<4} {u.username:<20} {'admin ' if u.is_admin else ''}{'' if u.is_active else 'DISABLED'}"
            )
    return 0


def cmd_user_disable(args) -> int:
    with SessionLocal() as db:
        ok = devices.disable_user(db, args.username)
    print("disabled, all devices revoked" if ok else "unknown user")
    return 0 if ok else 1


def cmd_audit(args) -> int:
    with SessionLocal() as db:
        for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(args.limit)):
            print(f"{e.at:%Y-%m-%d %H:%M:%S} {e.event:<18} {e.username or '-':<16} {e.detail}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("wait-for-db")
    w.add_argument("seconds", type=int, nargs="?", default=60)
    w.set_defaults(fn=cmd_wait_for_db)
    ic = sub.add_parser(
        "invite-create", help="make a single-use invite link for a Jellyfin username"
    )
    ic.add_argument("username")
    ic.add_argument("--hours", type=int)
    ic.add_argument("--admin", action="store_true")
    ic.set_defaults(fn=cmd_invite_create)
    sub.add_parser("invite-list").set_defaults(fn=cmd_invite_list)
    ir = sub.add_parser("invite-revoke")
    ir.add_argument("id", type=int)
    ir.set_defaults(fn=cmd_invite_revoke)
    dl = sub.add_parser("device-list")
    dl.add_argument("username", nargs="?")
    dl.set_defaults(fn=cmd_device_list)
    dr = sub.add_parser("device-revoke")
    dr.add_argument("id", type=int)
    dr.set_defaults(fn=cmd_device_revoke)
    sub.add_parser("user-list").set_defaults(fn=cmd_user_list)
    ud = sub.add_parser("user-disable")
    ud.add_argument("username")
    ud.set_defaults(fn=cmd_user_disable)
    au = sub.add_parser("audit")
    au.add_argument("--limit", type=int, default=30)
    au.set_defaults(fn=cmd_audit)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
