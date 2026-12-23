"""Release dates, looser searches, season states and the browse pages (human-owned)."""

from datetime import date

import pytest

from app.clients import seerr_parse
from app.clients.types import SearchResult
from app.services import filters, release, seasons, texts
from tests.test_pages import signed_in  # noqa: F401  (fixture)

TODAY = date(2026, 12, 23)


def movie(cinema, *home):
    dates = [{"type": 4, "release_date": f"{d}T00:00:00.000Z"} for d in home]
    return {
        "releaseDate": cinema,
        "releases": {"results": [{"iso_3166_1": "NL", "release_dates": dates}]},
    }


@pytest.mark.parametrize(
    "raw,expected",
    [
        (movie("2027-05-01"), ("soon_cinema", date(2027, 5, 1))),
        (movie("2026-12-16"), ("soon_in_cinema", None)),
        (movie("2026-12-16", "2027-03-03"), ("soon_home", date(2027, 3, 3))),
        (movie("2026-10-01", "2026-12-01"), None),
        (movie("2012-04-25"), None),
        ({}, None),
        ({"releaseDate": "", "releases": None}, None),
    ],
)
def test_when_a_film_can_be_watched_at_home(raw, expected):
    assert release.soon(raw, "movie", TODAY) == expected


def test_series_that_has_not_started():
    raw = {"firstAirDate": "2027-02-01"}
    assert release.soon(raw, "tv", TODAY) == ("soon_series", date(2027, 2, 1))
    assert texts.soon_text(("soon_series", date(2027, 2, 1)), "nl") == "Begint op 1 februari 2027."


def test_looser_queries():
    assert filters.looser_queries("intersteler") == ["interste", "inter"]
    assert filters.looser_queries("the godfater") == ["the godfa", "the godf", "the"]
    assert filters.looser_queries("ab") == []


def test_noise_and_repeats_are_dropped():
    def result(i, kind="tv", genres=()):
        return SearchResult(i, kind, "T", None, "", None, "requestable", genre_ids=genres)

    kept = filters.without_noise([result(1, genres=(10767, 35)), result(2, genres=(18,))])
    assert [r.tmdb_id for r in kept] == [2]
    seen = {("tv", 2)}
    assert [r.tmdb_id for r in filters.not_seen([result(2), result(3)], seen)] == [3]
    assert ("tv", 3) in seen


def test_season_states():
    media = {
        "seasons": [{"seasonNumber": 1, "status": 5}, {"seasonNumber": 2, "status": 1}],
        "requests": [
            {"status": 2, "seasons": [{"seasonNumber": 1}, {"seasonNumber": 3}]},
            {"status": 3, "seasons": [{"seasonNumber": 4}]},
        ],
    }
    assert seasons.season_states({"mediaInfo": media}) == {1: "available", 3: "processing"}


def test_trailer_address_is_built_here():
    def raw(key):
        return {"relatedVideos": [{"type": "Trailer", "site": "YouTube", "key": key, "url": "x"}]}

    assert seerr_parse.trailer_url(raw("sieV5FBL98Q")).endswith("watch?v=sieV5FBL98Q")
    assert seerr_parse.trailer_url(raw('"><script>')) is None


def test_genre_page(signed_in):  # noqa: F811
    client, state = signed_in
    assert "Comedy" in client.get("/genre/comedy?kind=tv&page=2").text
    call = [c for c in state["calls"] if c[1] == "/api/v1/discover/tv"][0]
    assert call[2]["genre"] == "35" and call[2]["page"] == "2"
    assert client.get("/genre/nope").status_code == 404


def test_new_in_jellyfin_row(signed_in):  # noqa: F811
    client, _ = signed_in
    assert "New in Jellyfin" in client.get("/discover").text


def test_partly_ready_series_offers_only_what_is_missing(signed_in):  # noqa: F811
    client, state = signed_in
    state["tv"] = {
        "name": "Severance",
        "seasons": [{"seasonNumber": n, "episodeCount": 9} for n in (1, 2)],
        "mediaInfo": {
            "status": 4,
            "seasons": [{"seasonNumber": 1, "status": 5}],
            "mediaUrl": "https://jellyfin.example/x",
        },
    }
    body = client.get("/title/tv/95396").text
    assert 'value="1" disabled' in body and "Request the rest" in body
    assert '<input type="hidden" name="season" value="2">' in body
    assert '<input type="hidden" name="season" value="1">' not in body
    assert 'href="https://jellyfin.example/x"' in body


def test_jellyfin_link_must_be_https():
    raw = {"title": "T", "mediaInfo": {"mediaUrl": "javascript:alert(1)"}}
    assert seerr_parse.parse_details(raw, 1, "movie").jellyfin_url is None
