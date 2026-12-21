"""Judge tests for tasks C04-C07 (app/services/cliformat.py). Human-owned."""

from datetime import UTC, datetime, timedelta

import pytest

from app.services.cliformat import expires_text, format_table, invite_message, short_label

NOW = datetime(2026, 12, 21, 20, 0, tzinfo=UTC)


@pytest.mark.task("C04")
def test_c04_format_table():
    assert format_table(["id", "name"], []) == "(none)"
    assert format_table(["id", "name"], [["1", "dad"], ["22", "zara-long"]]) == (
        "id  name\n1   dad\n22  zara-long"
    )
    out = format_table(["a", "b", "c"], [["x", "yy", ""], ["xxx", "", ""]])
    assert out == "a    b   c\nx    yy\nxxx"
    assert all(line == line.rstrip() for line in out.split("\n"))
    assert not out.endswith("\n")


@pytest.mark.task("C05")
@pytest.mark.parametrize(
    "delta,expected",
    [
        (timedelta(seconds=-5), "expired"),
        (timedelta(0), "expired"),
        (timedelta(seconds=10), "in 1 min"),
        (timedelta(minutes=59, seconds=59), "in 59 min"),
        (timedelta(hours=1), "in 1 h"),
        (timedelta(hours=47, minutes=59), "in 47 h"),
        (timedelta(hours=48), "in 2 days"),
        (timedelta(days=10, hours=5), "in 10 days"),
    ],
)
def test_c05_expires_text(delta, expected):
    assert expires_text(NOW + delta, NOW) == expected


@pytest.mark.task("C06")
@pytest.mark.parametrize(
    "text,width,expected",
    [
        ("hello", 10, "hello"),
        ("hello", 5, "hello"),
        ("hello world", 8, "hello w…"),
        ("hello world", 6, "hello…"),  # trailing space removed
        ("hello world", 7, "hello…"),
        ("hello", 1, "…"),
        ("a", 1, "a"),
        ("hello", 0, ""),
        ("hello", -3, ""),
        ("", 5, ""),
    ],
)
def test_c06_short_label(text, width, expected):
    assert short_label(text, width) == expected


@pytest.mark.task("C07")
def test_c07_invite_message():
    assert invite_message("dad", "https://x.dev/i#abc", 48) == (
        "Hi dad, here is your personal link for Scopeo: https://x.dev/i#abc\n"
        "It works once and expires in 48 hours. Open it on the device you want to use."
    )
