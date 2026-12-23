"""Choosing a quality for a request (human-owned)."""

import json

import pytest

from app.services import quality
from tests.test_pages import signed_in  # noqa: F401  (fixture)

NAMES = {4: "HD-1080p", 7: "720p or lower", 8: "2160p or lower", 9: "1080p or lower"}
PROFILES = {
    "server": {"activeProfileId": 9},
    "profiles": [{"id": i, "name": n} for i, n in NAMES.items()],
}


@pytest.fixture(autouse=True)
def _forget():
    quality._KNOWN.clear()
    yield
    quality._KNOWN.clear()


def test_choices():
    found = quality.choices(PROFILES)
    assert [(q.name, q.standard) for q in found] == [
        ("4K", False),
        ("1080p", True),
        ("720p", False),
    ]
    assert quality.choices({**PROFILES, "server": {"activeProfileId": 4}}) == []
    assert quality.choices({"server": {"activeProfileId": 4}, "profiles": [{"id": 4}]}) == []
    assert quality.choices({}) == []


def ask(client, state, **data):
    state.pop("posted", None)
    r = client.post(
        "/request", data={"tmdb_id": "1", "media_type": "movie"} | data, follow_redirects=False
    )
    return r.status_code, json.loads(state["posted"]) if "posted" in state else None


def test_request_with_a_quality(signed_in):  # noqa: F811
    client, state = signed_in
    state["profiles"] = PROFILES
    page = client.get("/title/movie/1").text
    assert 'value="4K"' in page and 'value="1080p" checked' in page
    assert ask(client, state, picture="4K")[1]["profileId"] == 8
    assert "profileId" not in ask(client, state, picture="1080p")[1]
    assert "profileId" not in ask(client, state)[1]
    assert ask(client, state, picture="8K") == (409, None)


def test_seasons_with_a_quality(signed_in):  # noqa: F811
    client, state = signed_in
    state["profiles"] = PROFILES
    data = {"media_type": "tv", "pick": "1", "season": ["1", "2"], "picture": "720p"}
    body = ask(client, state, **data)[1]
    assert (body["profileId"], body["seasons"]) == (7, [1, 2])


def test_series_that_is_there_keeps_its_quality(signed_in):  # noqa: F811
    client, state = signed_in
    state["profiles"] = PROFILES
    seasons = [{"seasonNumber": n, "episodeCount": 8} for n in (1, 2)]
    state["tv"] = {"name": "Show", "seasons": seasons}
    assert 'name="picture"' in client.get("/title/tv/5").text
    state["tv"]["mediaInfo"] = {"status": 4, "seasons": [{"seasonNumber": 1, "status": 5}]}
    page = client.get("/title/tv/5").text
    assert 'value="2"' in page and 'name="picture"' not in page


def test_no_choice_when_seerr_cannot_say(signed_in):  # noqa: F811
    client, _ = signed_in
    page = client.get("/title/movie/1")
    assert page.status_code == 200 and 'name="picture"' not in page.text
