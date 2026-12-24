"""Wiring of the helpers: several downloads per request, and the admin commands (human-owned)."""

from app import cli
from app.clients.types import MyRequest
from app.services import labels


def test_several_downloads_become_one_bar_with_a_note():
    downloads = (
        {"size": 1000, "sizeLeft": 500, "status": "downloading", "timeLeft": "00:10:00"},
        {"size": 1000, "sizeLeft": 0, "status": "completed", "timeLeft": "00:00:00"},
    )
    [row] = labels.merge_rows([MyRequest(1, 5, "tv", 2, 3, downloads)], {5: "Show"})
    assert (row.percent, row.state, row.eta) == (75, "downloading", "about 10 min")
    assert row.done == 75.0
    assert row.note == "2 downloads: 1 downloading, 1 importing"


def test_admin_output(capsys):
    cli.main(["invite-create", "dad"])
    out = capsys.readouterr().out
    assert "Hi dad, here is your personal link" in out and "expires in 48 hours" in out
    cli.main(["invite-list"])
    assert "open, expires in 47 h" in capsys.readouterr().out
    cli.main(["stats"])
    assert capsys.readouterr().out.strip() == "1 invite: 1 open"
    cli.main(["device-list"])
    assert capsys.readouterr().out.strip() == "(none)"


def test_client_ip_ignores_forged_forwarded_for():
    from starlette.requests import Request

    from app.web.deps import client_ip

    def make(headers):
        raw = [(k.encode(), v.encode()) for k, v in headers.items()]
        return Request({"type": "http", "headers": raw, "client": ("10.0.0.9", 1)})

    assert client_ip(make({"x-forwarded-for": "1.2.3.4"})) == "10.0.0.9"
    assert (
        client_ip(make({"x-forwarded-for": "1.2.3.4", "cf-connecting-ip": "5.6.7.8"})) == "5.6.7.8"
    )
