import pytest
from sqlalchemy import select

from app import cli
from app.models import Device, Invite, User
from tests.helpers import redeem_via_http


def test_invite_create_prints_link_once_and_stores_hash(capsys, db):
    assert cli.main(["invite-create", "dad", "--hours", "1"]) == 0
    out = capsys.readouterr().out
    link = [line for line in out.splitlines() if line.startswith("http")][0]
    assert link.startswith("http://testserver/i#")
    raw = link.split("#", 1)[1]
    assert raw not in out.replace(link, "")
    assert db.scalar(select(Invite)).token_hash != raw
    cli.main(["invite-list"])
    assert "dad" in capsys.readouterr().out and raw not in capsys.readouterr().out


def test_invalid_username_is_refused(capsys):
    assert cli.main(["invite-create", "bad name"]) == 1


def test_revoke_invite_and_device_and_disable_user(client, capsys, db):
    cli.main(["invite-create", "dad"])
    raw = capsys.readouterr().out.strip().splitlines()[-1].split("#", 1)[1]
    assert redeem_via_http(client, raw).status_code == 200
    assert client.get("/").status_code == 200
    dev = db.scalar(select(Device))
    assert cli.main(["device-revoke", str(dev.id)]) == 0
    assert client.get("/").status_code == 404
    assert cli.main(["device-revoke", str(dev.id)]) == 1
    cli.main(["invite-create", "dad"])
    capsys.readouterr()
    assert cli.main(["user-disable", "dad"]) == 0
    assert db.scalar(select(User)).is_active is False
    assert cli.main(["user-disable", "ghost"]) == 1


def test_audit_and_lists_run(capsys):
    cli.main(["invite-create", "dad"])
    for cmd in (["audit"], ["user-list"], ["device-list"], ["invite-list"]):
        assert cli.main(cmd) == 0
    assert "invite_created" in capsys.readouterr().out


def test_unknown_command_exits():
    with pytest.raises(SystemExit):
        cli.main(["bogus"])


def test_invite_message_says_one_hour_not_one_hours():
    from app.services.cliformat import invite_message

    assert "expires in 1 hour." in invite_message("dad", "https://x.dev/i#abc", 1)
