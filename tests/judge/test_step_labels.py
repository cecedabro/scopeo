"""Judge tests for tasks A09-A10 (app/services/labels.py). Human-owned."""

import pytest

from app.clients.types import MyRequest, Row
from app.services.labels import merge_rows, request_label


@pytest.mark.task("A09")
@pytest.mark.parametrize(
    "req,media,state,expected",
    [
        (2, 5, None, "Ready to watch"),
        (2, 5, "downloading", "Ready to watch"),  # available wins over everything
        (3, 1, None, "Declined"),
        (1, 2, None, "Waiting for approval"),
        (2, 3, "downloading", "Downloading"),
        (2, 3, "importing", "Almost ready"),
        (2, 3, "problem", "Problem, looking into it"),
        (2, 3, "waiting", "Waiting to start"),
        (2, 4, None, "Partly ready"),
        (2, 3, None, "Looking for a download"),
        (2, 2, None, "Requested"),
    ],
)
def test_a09_request_label(req, media, state, expected):
    assert request_label(req, media, state) == expected


def _req(rid, tmdb, status=2, media=3, downloads=(), kind="movie"):
    return MyRequest(rid, tmdb, kind, status, media, tuple(downloads))


DOWN = {"status": "downloading", "size": 2 * 1024**3, "sizeLeft": 1024**3, "timeLeft": "00:30:00"}


@pytest.mark.task("A10")
def test_a10_row_with_download():
    rows = merge_rows([_req(1, 10, downloads=[DOWN])], {10: "Dune"})
    assert rows == [
        Row("Dune", "movie", "Downloading", "downloading", 50, "about 30 min", "2.0 GB", None, 10)
    ]


@pytest.mark.task("A10")
def test_a10_row_without_download_and_unknown_title():
    rows = merge_rows([_req(1, 10, media=2)], {})
    assert rows == [Row("Unknown title", "movie", "Requested", None, None, None, None, None, 10)]


@pytest.mark.task("A10")
def test_a10_order_running_downloads_first_then_newest():
    reqs = [_req(1, 1), _req(2, 2, downloads=[DOWN]), _req(3, 3), _req(4, 4, status=1, media=2)]
    titles = {1: "A", 2: "B", 3: "C", 4: "D"}
    assert [r.title for r in merge_rows(reqs, titles)] == ["B", "D", "C", "A"]


@pytest.mark.task("A10")
def test_a10_available_request_with_leftover_download_entry():
    done = {"status": "completed", "size": 100, "sizeLeft": 0, "timeLeft": "00:00:00"}
    row = merge_rows([_req(1, 1, media=5, downloads=[done])], {1: "X"})[0]
    assert row.label == "Ready to watch" and row.percent == 100


@pytest.mark.task("A10")
def test_a10_empty():
    assert merge_rows([], {}) == []
