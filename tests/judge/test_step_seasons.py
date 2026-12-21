"""Judge tests for tasks D08-D11 (app/services/seasons.py). Human-owned."""

import pytest

from app.services.seasons import available_seasons, parse_seasons, season_text, seasons_body


@pytest.mark.task("D08")
@pytest.mark.parametrize(
    "raw,expected",
    [
        (["1"], [1]),
        (["3", "1", "2", "2"], [1, 2, 3]),
        ([" 4 "], [4]),
        (["10", "99"], [10, 99]),
        (["01"], [1]),
        ([], None),
        (None, None),
        ("1", None),
        (["0"], None),
        (["100"], None),
        (["-1"], None),
        (["1.5"], None),
        (["a"], None),
        ([""], None),
        (["1", "x"], None),
        ([1], None),
        (["１"], None),
        ([str(i) for i in range(1, 52)], None),
    ],
)
def test_d08_parse_seasons(raw, expected):
    assert parse_seasons(raw) == expected


@pytest.mark.task("D09")
@pytest.mark.parametrize(
    "seasons,expected",
    [
        ([], "All seasons"),
        ([2], "Season 2"),
        ([2, 2], "Season 2"),
        ([1, 2], "Seasons 1-2"),
        ([1, 2, 3], "Seasons 1-3"),
        ([1, 3, 5], "Seasons 1, 3, 5"),
        ([1, 2, 4, 5], "Seasons 1-2, 4-5"),
        ([5, 4, 2, 1], "Seasons 1-2, 4-5"),
        ([1, 2, 3, 5, 7, 8], "Seasons 1-3, 5, 7-8"),
    ],
)
def test_d09_season_text(seasons, expected):
    assert season_text(seasons) == expected


@pytest.mark.task("D10")
def test_d10_seasons_body():
    assert seasons_body(5, [2, 1, 2]) == {"mediaType": "tv", "mediaId": 5, "seasons": [1, 2]}
    assert seasons_body(5, []) == {"mediaType": "tv", "mediaId": 5, "seasons": "all"}


@pytest.mark.task("D11")
def test_d11_available_seasons():
    raw = {
        "seasons": [
            {"seasonNumber": 0, "episodeCount": 3},
            {"seasonNumber": 2, "episodeCount": 8},
            {"seasonNumber": 1, "episodeCount": 10},
            {"seasonNumber": 3, "episodeCount": 0},
            {"seasonNumber": 4},
            {"seasonNumber": True, "episodeCount": 5},
            {"seasonNumber": "5", "episodeCount": 5},
            {"seasonNumber": 6, "episodeCount": "7"},
            "junk",
            {"seasonNumber": 2, "episodeCount": 8},
        ]
    }
    assert available_seasons(raw) == [1, 2]
    assert available_seasons({}) == []
    assert available_seasons({"seasons": None}) == []
