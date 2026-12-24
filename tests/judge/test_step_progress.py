"""Judge tests for tasks A04-A08 (app/services/progress.py). Human-owned."""

import pytest

from app.services.progress import download_state, eta_text, human_size, percent, pick_download


@pytest.mark.task("A04")
def test_a04_percent():
    assert percent(1000, 1000) == 0
    assert percent(1000, 0) == 100
    assert percent(1000, 250) == 75
    assert percent(3, 2) == 33  # rounds down
    assert percent(8709331129, 6498271232) == 25


@pytest.mark.task("A04")
def test_a04_percent_edges():
    assert percent(0, 0) == 0
    assert percent(-5, 1) == 0
    assert percent(100, 150) == 0  # more left than the size: never negative
    assert percent(100, -5) == 100  # never above 100


@pytest.mark.task("A05")
@pytest.mark.parametrize(
    "entry,expected",
    [
        ({"status": "downloading", "size": 100, "sizeLeft": 50}, "downloading"),
        ({"status": "completed", "size": 100, "sizeLeft": 0}, "importing"),
        ({"status": "downloading", "size": 100, "sizeLeft": 0}, "importing"),
        ({"status": "paused", "size": 100, "sizeLeft": 50}, "waiting"),
        ({"status": "queued"}, "waiting"),
        ({"status": "delay"}, "waiting"),
        ({"status": "failed"}, "problem"),
        ({"status": "warning"}, "connecting"),
        ({"status": "downloadClientUnavailable"}, "problem"),
        ({"status": "something new"}, "waiting"),
        ({}, "waiting"),
    ],
)
def test_a05_download_state(entry, expected):
    assert download_state(entry) == expected


@pytest.mark.task("A06")
def test_a06_pick_download():
    assert pick_download([]) is None
    only = {"status": "paused", "size": 10, "sizeLeft": 5}
    assert pick_download([only]) is only
    small = {"status": "downloading", "size": 100, "sizeLeft": 10}
    big = {"status": "downloading", "size": 100, "sizeLeft": 90}
    done = {"status": "completed", "size": 100, "sizeLeft": 0}
    assert pick_download([done, small, big]) is big  # the running one with most left
    assert pick_download([done, only]) is done  # nothing running: the first


@pytest.mark.task("A07")
@pytest.mark.parametrize(
    "value,expected",
    [
        ("02:31:54", "about 2 h 31 min"),
        ("01:00:10", "about 1 h"),
        ("00:45:00", "about 45 min"),
        ("00:00:59", "less than a minute"),
        ("00:00:00", "less than a minute"),
        ("23:59:59", "about 23 h 59 min"),
        ("24:00:00", "more than a day"),
        ("130:00:00", "more than a day"),
        (None, None),
        ("", None),
        ("soon", None),
        ("1:2", None),
        ("aa:bb:cc", None),
    ],
)
def test_a07_eta_text(value, expected):
    assert eta_text(value) == expected


@pytest.mark.task("A08")
@pytest.mark.parametrize(
    "n,expected",
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1048576, "1.0 MB"),
        (1493566912, "1.4 GB"),
        (8709331129, "8.1 GB"),
        (1099511627776, "1.0 TB"),
        (5 * 1099511627776, "5.0 TB"),
        (2048 * 1099511627776, "2048.0 TB"),
    ],
)
def test_a08_human_size(n, expected):
    assert human_size(n) == expected
