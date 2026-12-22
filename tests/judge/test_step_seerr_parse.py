"""Judge tests for tasks A01-A03 (app/clients/seerr_parse.py). Human-owned: the agent never edits."""

import pytest

from app.clients.seerr_parse import parse_request, parse_search, request_body
from app.clients.types import MyRequest, SearchResult

MOVIE = {
    "id": 1170608,
    "mediaType": "movie",
    "title": "Dune: Part Three",
    "releaseDate": "2026-12-15",
    "overview": "Short.",
    "posterPath": "/abc.jpg",
}
TV = {
    "id": 5,
    "mediaType": "tv",
    "name": "Some Show",
    "firstAirDate": "2020-03-01",
    "overview": "",
    "posterPath": None,
}
PERSON = {"id": 9, "mediaType": "person", "name": "An Actor"}


@pytest.mark.task("A01")
def test_a01_parse_search_movie_and_tv_and_skips_people():
    out = parse_search({"results": [MOVIE, PERSON, TV]})
    assert out == [
        SearchResult(
            1170608,
            "movie",
            "Dune: Part Three",
            "2026",
            "Short.",
            "https://image.tmdb.org/t/p/w342/abc.jpg",
            "requestable",
        ),
        SearchResult(5, "tv", "Some Show", "2020", "", None, "requestable"),
    ]


@pytest.mark.task("A01")
def test_a01_status_from_media_info():
    def status(code):
        item = dict(MOVIE, mediaInfo={"status": code})
        return parse_search({"results": [item]})[0].status

    assert [status(c) for c in (1, 2, 3, 4, 5)] == [
        "requestable",
        "pending",
        "processing",
        "partial",
        "available",
    ]
    assert parse_search({"results": [MOVIE]})[0].status == "requestable"


@pytest.mark.task("A01")
def test_a01_missing_pieces_and_long_overview():
    bare = {"id": 1, "mediaType": "movie", "title": "No Date"}
    r = parse_search({"results": [bare]})[0]
    assert (r.year, r.overview, r.poster_url) == (None, "", None)
    long = dict(MOVIE, overview="word " * 100)
    out = parse_search({"results": [long]})[0].overview
    assert len(out) == 300 and out.endswith("…")
    assert parse_search({}) == []
    assert parse_search({"results": [{"id": 2, "mediaType": "movie"}]}) == []  # no title: skipped


REQUEST = {
    "id": 36,
    "status": 2,
    "type": "movie",
    "media": {
        "tmdbId": 278927,
        "status": 3,
        "downloadStatus": [
            {
                "externalId": 121,
                "size": 8709331129,
                "sizeLeft": 6498271232,
                "status": "downloading",
                "timeLeft": "02:31:54",
            }
        ],
    },
    "requestedBy": {"id": 3, "email": "x@example.org"},
}


@pytest.mark.task("A02")
def test_a02_parse_request_with_download():
    r = parse_request(REQUEST)
    assert r == MyRequest(36, 278927, "movie", 2, 3, (REQUEST["media"]["downloadStatus"][0],))


@pytest.mark.task("A02")
def test_a02_parse_request_without_download_or_media_status():
    raw = {"id": 1, "status": 1, "type": "tv", "media": {"tmdbId": 7}}
    r = parse_request(raw)
    assert (r.request_id, r.tmdb_id, r.media_type, r.request_status, r.media_status) == (
        1,
        7,
        "tv",
        1,
        1,
    )
    assert r.downloads == ()
    raw["media"]["downloadStatus"] = None
    assert parse_request(raw).downloads == ()


@pytest.mark.task("A03")
def test_a03_request_body():
    assert request_body(603, "movie") == {"mediaType": "movie", "mediaId": 603}
    assert request_body(1399, "tv") == {"mediaType": "tv", "mediaId": 1399, "seasons": "all"}
    with pytest.raises(ValueError):
        request_body(1, "person")
