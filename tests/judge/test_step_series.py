"""Judge tests for tasks C01-C03 (app/services/series.py). Human-owned."""

import pytest

from app.services.series import combine_downloads, download_note, time_to_seconds


@pytest.mark.task("C01")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("00:00:00", 0),
        ("01:02:03", 3723),
        ("02:31:54", 9114),
        ("100:00:00", 360000),
        ("00:90:00", 5400),
        ("1:2:3", 3723),
        ("", None),
        (None, None),
        (5, None),
        ("01:02", None),
        ("01:02:03:04", None),
        ("-1:00:00", None),
        ("aa:00:00", None),
        ("01::03", None),
        (" 1:00:00", None),
        ("١:00:00", None),
    ],
)
def test_c01_time_to_seconds(raw, expected):
    assert time_to_seconds(raw) == expected


def E(size, left, status, tl=None):
    return {"size": size, "sizeLeft": left, "status": status, "timeLeft": tl}


@pytest.mark.task("C02")
def test_c02_combine_downloads():
    assert combine_downloads([]) is None
    got = combine_downloads(
        [
            E(100, 50, "downloading", "00:10:00"),
            E(200, 200, "queued", "01:00:00"),
            E(50, 0, "completed"),
        ]
    )
    assert got == {"size": 350, "sizeLeft": 250, "status": "downloading", "timeLeft": "01:00:00"}


@pytest.mark.task("C02")
def test_c02_status_rules_and_missing_values():
    assert (
        combine_downloads([E(10, 0, "completed"), E(10, 0, "completed")])["status"] == "completed"
    )
    assert combine_downloads([E(10, 5, "paused"), E(10, 0, "completed")])["status"] == "paused"
    assert combine_downloads([E(10, 5, "failed"), E(10, 5, "paused")])["status"] == "failed"
    assert (
        combine_downloads([E(10, 5, "failed"), E(10, 5, "downloading")])["status"] == "downloading"
    )
    got = combine_downloads(
        [{"status": "queued"}, {"size": None, "sizeLeft": None, "timeLeft": "bad"}]
    )
    assert got == {"size": 0, "sizeLeft": 0, "status": "paused", "timeLeft": None}
    assert set(got) == {"size", "sizeLeft", "status", "timeLeft"}
    assert combine_downloads([E(5, 5, "downloading", "00:00:09")]) == {
        "size": 5,
        "sizeLeft": 5,
        "status": "downloading",
        "timeLeft": "00:00:09",
    }


@pytest.mark.task("C03")
def test_c03_download_note():
    assert download_note([]) is None
    assert download_note([E(1, 1, "downloading")]) is None
    entries = [
        E(1, 1, "downloading"),
        E(1, 1, "downloading"),
        E(1, 0, "completed"),
        E(1, 1, "queued"),
    ]
    assert download_note(entries) == "4 downloads: 2 downloading, 1 importing, 1 waiting"
    assert download_note([E(1, 1, "failed"), E(1, 1, "failed")]) == "2 downloads: 2 problem"
    assert (
        download_note([E(1, 1, "paused"), E(1, 1, "failed")]) == "2 downloads: 1 waiting, 1 problem"
    )
