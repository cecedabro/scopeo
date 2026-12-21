"""Judge tests for tasks D12-D16 (app/services/filters.py). Human-owned."""

import pytest

from app.clients.types import SearchResult
from app.services.filters import (
    dedupe_results,
    filter_results,
    invite_stats,
    parse_flag,
    parse_kind,
)


def R(i, kind="movie", status="requestable"):
    return SearchResult(i, kind, f"T{i}", "2020", "", None, status)


@pytest.mark.task("D12")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("movie", "movie"),
        ("tv", "tv"),
        ("all", "all"),
        (None, "all"),
        ("", "all"),
        ("Movie", "all"),
        (" tv", "all"),
    ],
)
def test_d12_parse_kind(raw, expected):
    assert parse_kind(raw) == expected


@pytest.mark.task("D13")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1", True),
        ("on", True),
        ("true", True),
        ("yes", True),
        (" ON ", True),
        ("True", True),
        ("0", False),
        ("off", False),
        ("", False),
        (None, False),
        ("2", False),
        (1, False),
        ("no", False),
    ],
)
def test_d13_parse_flag(raw, expected):
    assert parse_flag(raw) is expected


@pytest.mark.task("D14")
def test_d14_filter_results():
    items = [
        R(1),
        R(2, "tv"),
        R(3, "movie", "available"),
        R(4, "tv", "available"),
        R(5, "movie", "pending"),
    ]
    assert [r.tmdb_id for r in filter_results(items, "all", False)] == [1, 2, 3, 4, 5]
    assert [r.tmdb_id for r in filter_results(items, "movie", False)] == [1, 3, 5]
    assert [r.tmdb_id for r in filter_results(items, "tv", False)] == [2, 4]
    assert [r.tmdb_id for r in filter_results(items, "all", True)] == [1, 2, 5]
    assert [r.tmdb_id for r in filter_results(items, "tv", True)] == [2]
    assert [r.tmdb_id for r in filter_results(items, "whatever", False)] == [1, 2, 3, 4, 5]
    assert filter_results([], "tv", True) == []


@pytest.mark.task("D15")
def test_d15_dedupe_results():
    a, b, c, d = R(1), R(1, "tv"), R(1), R(2)
    assert dedupe_results([a, b, c, d]) == [a, b, d]
    assert dedupe_results([]) == []


@pytest.mark.task("D16")
@pytest.mark.parametrize(
    "states,expected",
    [
        ([], "No invites yet."),
        (["used"], "1 invite: 1 used"),
        (["open", "used", "used"], "3 invites: 2 used, 1 open"),
        (
            ["revoked", "expired", "open", "used", "used", "used"],
            "6 invites: 3 used, 1 open, 1 expired, 1 revoked",
        ),
        (["weird"], "1 invite"),
        (["used", "weird"], "2 invites: 1 used"),
    ],
)
def test_d16_invite_stats(states, expected):
    assert invite_stats(states) == expected
