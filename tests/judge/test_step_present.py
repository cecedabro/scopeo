"""Judge tests for tasks B05-B10 (app/services/present.py). Human-owned."""

from datetime import UTC, datetime

import pytest

from app.clients.types import Row
from app.services.present import (
    badge_class,
    bar_text,
    page_slice,
    relative_time,
    result_action,
    summary_line,
)

NOW = datetime(2026, 12, 21, 20, 0, 0, tzinfo=UTC)


@pytest.mark.task("B05")
@pytest.mark.parametrize(
    "iso,expected",
    [
        ("2026-12-21T19:59:30.000Z", "just now"),
        ("2026-12-21T20:00:00Z", "just now"),
        ("2026-12-21T20:30:00Z", "just now"),  # in the future
        ("2026-12-21T19:59:00Z", "1 min ago"),
        ("2026-12-21T19:15:01Z", "44 min ago"),
        ("2026-12-21T19:00:00Z", "1 h ago"),
        ("2026-12-21T01:00:00+00:00", "19 h ago"),
        ("2026-12-20T20:00:00Z", "yesterday"),
        ("2026-12-20T00:00:00Z", "yesterday"),
        ("2026-12-19T19:00:00Z", "2 days ago"),
        ("2026-12-01T20:00:00Z", "20 days ago"),
        ("2026-11-21T20:00:00Z", "2026-11-21"),
        ("2025-01-05T08:00:00.123Z", "2025-01-05"),
        ("2026-12-21T19:00:00", "1 h ago"),  # no zone counts as UTC
        ("2026-12-21T21:00:00+02:00", "1 h ago"),  # 19:00 UTC
    ],
)
def test_b05_relative_time(iso, expected):
    assert relative_time(iso, NOW) == expected


@pytest.mark.task("B05")
@pytest.mark.parametrize("bad", [None, "", "yesterday", "2026-13-45", 5])
def test_b05_relative_time_bad(bad):
    assert relative_time(bad, NOW) is None


@pytest.mark.task("B06")
@pytest.mark.parametrize(
    "label,expected",
    [
        ("Ready to watch", "good"),
        ("Downloading", "busy"),
        ("Almost ready", "busy"),
        ("Partly ready", "busy"),
        ("Declined", "bad"),
        ("Problem, looking into it", "bad"),
        ("Waiting for approval", "wait"),
        ("Waiting to start", "wait"),
        ("Looking for a download", "wait"),
        ("Requested", "wait"),
        ("something else", "wait"),
    ],
)
def test_b06_badge_class(label, expected):
    assert badge_class(label) == expected


@pytest.mark.task("B07")
@pytest.mark.parametrize(
    "status,expected",
    [
        ("requestable", ("Request", True)),
        ("pending", ("Already requested", False)),
        ("processing", ("On its way", False)),
        ("partial", ("Partly available", False)),
        ("available", ("Ready to watch", False)),
        ("nonsense", ("Request", True)),
    ],
)
def test_b07_result_action(status, expected):
    assert result_action(status) == expected


def _row(label="Requested", state=None):
    return Row("T", "movie", label, state, None, None, None)


@pytest.mark.task("B08")
def test_b08_summary_line():
    assert summary_line([]) == "No requests yet."
    assert summary_line([_row()]) == "1 request"
    assert summary_line([_row(), _row()]) == "2 requests"
    rows = [
        _row("Downloading", "downloading"),
        _row("Ready to watch"),
        _row("Almost ready", "importing"),
        _row(),
    ]
    assert summary_line(rows) == "4 requests, 2 downloading, 1 ready"
    assert summary_line([_row("Ready to watch")]) == "1 request, 1 ready"
    assert summary_line([_row("Downloading", "downloading")]) == "1 request, 1 downloading"


@pytest.mark.task("B09")
def test_b09_bar_text():
    assert bar_text(None, "about 2 h", "8.1 GB") == ""
    assert bar_text(42, "about 2 h", "8.1 GB") == "42% of 8.1 GB, about 2 h left"
    assert bar_text(100, None, None) == "100%"
    assert bar_text(7, None, "1.0 GB") == "7% of 1.0 GB"
    assert bar_text(0, "less than a minute", None) == "0%, less than a minute left"
    assert bar_text(50, "", "") == "50%"


@pytest.mark.task("B10")
def test_b10_page_slice():
    items = list(range(10))
    assert page_slice(items, 1, 4) == ([0, 1, 2, 3], False, True)
    assert page_slice(items, 2, 4) == ([4, 5, 6, 7], True, True)
    assert page_slice(items, 3, 4) == ([8, 9], True, False)
    assert page_slice(items, 4, 4) == ([], True, False)
    assert page_slice(items, 0, 4) == ([0, 1, 2, 3], False, True)
    assert page_slice(items, -3, 4) == ([0, 1, 2, 3], False, True)
    assert page_slice([], 1, 4) == ([], False, False)
    assert page_slice(items, 1, 10) == (items, False, False)
    assert page_slice(items, 1, 0) == ([0], False, True)
