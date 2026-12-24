"""Admin commands, run in the pod: `kubectl -n scopeo exec deploy/scopeo -- python -m app.cli <command>`.
This is the only way to create invites, users and to revoke devices (there is no admin page on the
public hostname)."""

import argparse
import sys
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.clients import uitkijk
from app.config import get_settings
from app.db import SessionLocal, engine
from app.models import AuditEvent, Device, DownloadEvent, Invite, User
from app.services import cinema_list, cliformat, devices, filters, invites, present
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
    hours = args.hours or settings.invite_hours
    link = invites.link(settings, raw)
    print(f"Invite #{invite.id} for {invite.username}, single use. The link is shown only once.")
    print("Message to send:\n")
    print(cliformat.invite_message(invite.username, link, hours))
    print("\nLink:")
    print(link)
    return 0


def _invite_state(invite: Invite, now: datetime) -> str:
    if invite.revoked_at:
        return "revoked"
    if invite.used_at:
        return "used"
    return "expired" if invite.expires_at <= now else "open"


def cmd_invite_list(_args) -> int:
    now = datetime.now(UTC)
    rows = []
    with SessionLocal() as db:
        for i in db.scalars(select(Invite).order_by(Invite.id.desc()).limit(30)):
            state = _invite_state(i, now)
            if state == "open":
                state = f"open, expires {cliformat.expires_text(i.expires_at, now)}"
            rows.append([f"#{i.id}", i.username, state])
    print(cliformat.format_table(["ID", "USER", "STATE"], rows))
    return 0


def cmd_stats(_args) -> int:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        print(filters.invite_stats([_invite_state(i, now) for i in db.scalars(select(Invite))]))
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
        now = datetime.now(UTC)
        rows = []
        for d, u in db.execute(q.limit(50)):
            state = (
                "revoked" if d.revoked_at else ("signed in" if d.seerr_session else "no login yet")
            )
            seen = present.relative_time(d.last_seen_at.isoformat(), now) or "-"
            rows.append([f"#{d.id}", u.username, state, seen, cliformat.short_label(d.label, 50)])
    print(cliformat.format_table(["ID", "USER", "STATE", "LAST SEEN", "DEVICE"], rows))
    return 0


def cmd_device_revoke(args) -> int:
    with SessionLocal() as db:
        ok = devices.revoke(db, args.id)
    print("revoked" if ok else "nothing to revoke")
    return 0 if ok else 1


def cmd_user_list(_args) -> int:
    with SessionLocal() as db:
        rows = [
            [
                f"#{u.id}",
                u.username,
                "admin" if u.is_admin else "",
                "" if u.is_active else "DISABLED",
            ]
            for u in db.scalars(select(User).order_by(User.id))
        ]
    print(cliformat.format_table(["ID", "USER", "ROLE", "STATE"], rows))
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


def cmd_history(args) -> int:
    """What happened to requests and downloads. The words may be a part of the title."""
    zone = ZoneInfo(get_settings().timezone)
    q = select(DownloadEvent).order_by(DownloadEvent.id.desc()).limit(args.limit)
    if args.title:
        q = q.where(DownloadEvent.title.icontains(" ".join(args.title), autoescape=True))
    with SessionLocal() as db:
        for e in reversed(db.scalars(q).all()):
            when = e.at.astimezone(zone)
            print(f"{when:%Y-%m-%d %H:%M:%S}  {e.title[:30]:<30}  {e.state:<11}  {e.detail}")
    return 0


def cmd_cinema_refresh(_args) -> int:
    with SessionLocal() as db:
        try:
            films = cinema_list.refresh(db, uitkijk.read, uitkijk.PAUSE)
        except (uitkijk.CinemaError, cinema_list.ListError) as exc:
            print(exc, file=sys.stderr)
            return 1
    without = sum(1 for f in films if f.year is None)
    print(f"{len(films)} films from De Uitkijk, {without} without a year")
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
    sub.add_parser("stats", help="one line about invites").set_defaults(fn=cmd_stats)
    sub.add_parser("user-list").set_defaults(fn=cmd_user_list)
    ud = sub.add_parser("user-disable")
    ud.add_argument("username")
    ud.set_defaults(fn=cmd_user_disable)
    au = sub.add_parser("audit")
    au.add_argument("--limit", type=int, default=30)
    au.set_defaults(fn=cmd_audit)
    hi = sub.add_parser("history", help="every step of the requests and downloads")
    hi.add_argument("title", nargs="*", help="(part of) a title; without it: everything")
    hi.add_argument("--limit", type=int, default=60)
    hi.set_defaults(fn=cmd_history)
    sub.add_parser(
        "cinema-refresh", help="read the films of De Uitkijk (a daily job does this)"
    ).set_defaults(fn=cmd_cinema_refresh)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
