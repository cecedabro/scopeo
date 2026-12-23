"""Search / request / my-requests pages with a fake Seerr (human-owned). They use the agent's helper
functions, so they only run once the whole of loop B is done (task B10 is the last one)."""

import re

import httpx
import pytest

from app.clients.seerr import SeerrClient
from app.main import app
from app.services import devices
from app.web.deps import get_seerr
from tests.helpers import make_invite, redeem_via_http

pytestmark = pytest.mark.task("B10")

SEARCH = {
    "results": [
        {
            "id": 1,
            "mediaType": "movie",
            "title": "Dune",
            "releaseDate": "2021-09-15",
            "overview": "Sand.",
            "posterPath": "/a.jpg",
        },
        {
            "id": 2,
            "mediaType": "movie",
            "title": "Dune 2",
            "releaseDate": "2024-02-27",
            "overview": "More sand.",
            "mediaInfo": {"status": 5},
        },
        {"id": 3, "mediaType": "person", "name": "Someone"},
    ]
}
REQUESTS = {
    "results": [
        {
            "id": 10,
            "status": 2,
            "type": "movie",
            "media": {
                "tmdbId": 1,
                "status": 3,
                "downloadStatus": [
                    {"size": 1000, "sizeLeft": 250, "status": "downloading", "timeLeft": "01:30:00"}
                ],
            },
        },
        {"id": 9, "status": 1, "type": "movie", "media": {"tmdbId": 2, "status": 2}},
    ]
}


def build_seerr(state):
    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"].append(
            (
                request.method,
                request.url.path,
                dict(request.url.params),
                request.headers.get("cookie"),
            )
        )
        mode = state.get("mode")
        if mode == "expired":
            return httpx.Response(401)
        if mode == "down":
            return httpx.Response(500)
        path = request.url.path
        if path == "/api/v1/search":
            return httpx.Response(200, json=SEARCH)
        if path == "/api/v1/request" and request.method == "GET":
            return httpx.Response(200, json=REQUESTS)
        if path == "/api/v1/request" and request.method == "POST":
            if mode == "quota":
                return httpx.Response(403, json={"message": "quota"})
            state["posted"] = request.content
            return httpx.Response(201, json={"id": 11})
        if path.startswith("/api/v1/discover/"):
            return httpx.Response(200, json=SEARCH)
        if path.endswith("/recommendations"):
            return httpx.Response(200, json=SEARCH)
        if path in ("/api/v1/service/radarr", "/api/v1/service/sonarr") and "profiles" in state:
            return httpx.Response(200, json=[{"id": 0, "isDefault": True, "is4k": False}])
        if path in ("/api/v1/service/radarr/0", "/api/v1/service/sonarr/0"):
            return httpx.Response(200, json=state["profiles"])
        if path == "/api/v1/media":
            media = {"mediaType": "movie", "tmdbId": 2, "status": 5}
            return httpx.Response(200, json={"results": [media]})
        if path.startswith("/api/v1/tv/"):
            return httpx.Response(200, json=state.get("tv", {}))
        if path.startswith("/api/v1/movie/"):
            return httpx.Response(
                200, json={"title": {"1": "Dune", "2": "Dune 2"}[path.rsplit("/", 1)[1]]}
            )
        return httpx.Response(404)

    return SeerrClient("http://seerr.test", transport=httpx.MockTransport(handler))


@pytest.fixture
def signed_in(client, db):
    state = {"calls": []}
    app.dependency_overrides[get_seerr] = lambda: build_seerr(state)
    _, raw = make_invite(db, "dad")
    assert redeem_via_http(client, raw).status_code == 200
    from app.models import Device

    device = db.query(Device).one()
    device.user.seerr_user_id = 7
    devices.set_seerr_session(db, device, "connect.sid=abc")
    db.commit()
    yield client, state
    app.dependency_overrides.clear()


def test_home_goes_to_requests(signed_in):
    client, _ = signed_in
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/discover"


def test_requests_page_shows_titles_progress_and_only_my_requests(signed_in):
    client, state = signed_in
    r = client.get("/requests")
    assert r.status_code == 200
    body = r.text
    assert (
        "Dune" in body
        and "Downloading" in body
        and "75%" in body
        and "Waiting for approval" in body
    )
    assert body.index("Dune</strong>") < body.index("Dune 2</strong>")  # downloading first
    listing = [c for c in state["calls"] if c[1] == "/api/v1/request"][0]
    assert listing[2]["requestedBy"] == "7"
    assert listing[3] == "connect.sid=abc"


def test_search_page_and_request_button(signed_in):
    client, _ = signed_in
    body = client.get("/search", params={"q": "dune"}).text
    assert "Dune" in body and "2021" in body and "Someone" not in body
    assert 'href="/title/movie/1"' in body
    assert ">Ready</span>" in body


def test_search_with_short_or_missing_query_does_not_call_seerr(signed_in):
    client, state = signed_in
    assert client.get("/search").status_code == 200
    assert client.get("/search", params={"q": "a"}).status_code == 200
    assert not [c for c in state["calls"] if c[1] == "/api/v1/search"]


def test_search_escapes_the_query(signed_in):
    client, _ = signed_in
    body = client.get("/search", params={"q": '"><script>alert(1)</script>'}).text
    assert "<script>alert(1)</script>" not in body


def test_request_posts_to_seerr_and_redirects(signed_in):
    client, state = signed_in
    r = client.post(
        "/request", data={"tmdb_id": "1", "media_type": "movie"}, follow_redirects=False
    )
    assert r.status_code == 303 and r.headers["location"] == "/requests?requested=1"
    assert b'"mediaId":1' in state["posted"].replace(b" ", b"")


@pytest.mark.parametrize(
    "data",
    [
        {"tmdb_id": "abc", "media_type": "movie"},
        {"tmdb_id": "1", "media_type": "person"},
        {"tmdb_id": "-1", "media_type": "movie"},
        {},
    ],
)
def test_bad_request_form_is_rejected_without_calling_seerr(signed_in, data):
    client, state = signed_in
    assert client.post("/request", data=data).status_code == 400
    assert not [c for c in state["calls"] if c[0] == "POST"]


def test_quota_refusal_shows_a_message_and_keeps_the_login(signed_in):
    client, state = signed_in
    state["mode"] = "quota"
    r = client.post("/request", data={"tmdb_id": "1", "media_type": "movie"})
    assert r.status_code == 403 and "used up" in r.text
    state["mode"] = None
    assert client.get("/requests").status_code == 200


def test_expired_seerr_session_sends_back_to_login(signed_in):
    client, state = signed_in
    state["mode"] = "expired"
    r = client.get("/requests", follow_redirects=False)
    assert r.status_code == 303
    state["mode"] = None
    assert "Sign in" in client.get("/").text or "password" in client.get("/").text.lower()


def test_seerr_down_shows_friendly_error(signed_in):
    client, state = signed_in
    state["mode"] = "down"
    r = client.get("/requests")
    assert r.status_code == 503 and "try again" in r.text.lower()


def test_pages_need_a_device(client):
    for path in ("/requests", "/search"):
        r = client.get(path)
        from app.web.gate import BLANK_BODY

        assert r.status_code == 404 and r.content == BLANK_BODY


def test_search_words_are_percent_encoded_because_seerr_rejects_plus(signed_in):
    client, _ = signed_in
    seen = []
    base = build_seerr({"calls": []})

    def handler(request):
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200, json=SEARCH)

    app.dependency_overrides[get_seerr] = lambda: SeerrClient(
        base._base, httpx.MockTransport(handler)
    )
    client.get("/search", params={"q": "tom & jerry (1940)!"})
    assert seen == ["/api/v1/search?query=tom%20%26%20jerry%20%281940%29%21&page=1"]


def test_dutch_browser_gets_dutch_pages(signed_in):
    client, _ = signed_in
    nl = {"accept-language": "nl-NL,nl;q=0.9"}
    body = client.get("/requests", headers=nl).text
    assert 'lang="nl"' in body and "Jouw aanvragen" in body and "Wordt gedownload" in body
    assert "nog ongeveer 1 u 30 min" in body and "2 aanvragen, 1 bezig met downloaden" in body
    assert "Nog niet in Jellyfin" in client.get("/search", params={"q": "dune"}, headers=nl).text
    assert "Your requests" in client.get("/requests").text


def test_search_filters(signed_in):
    client, _ = signed_in
    hidden = client.get("/search", params={"q": "dune", "hide": "1"}).text
    assert "Dune 2" not in hidden and 'href="/title/movie/1"' in hidden
    assert "Nothing found" in client.get("/search", params={"q": "dune", "kind": "tv"}).text


def test_season_picker_and_request(signed_in):
    client, state = signed_in
    state["tv"] = {
        "name": "Severance",
        "seasons": [
            {"seasonNumber": 0, "episodeCount": 1},
            {"seasonNumber": 1, "episodeCount": 9},
            {"seasonNumber": 2, "episodeCount": 10},
        ],
    }
    body = client.get("/title/tv/95396").text
    assert "Severance" in body and body.count('name="season"') == 2
    r = client.post(
        "/request",
        data={"tmdb_id": "95396", "media_type": "tv", "pick": "1", "season": ["2", "1"]},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/requests?requested=1&seasons=1,2"
    assert b'"seasons":[1,2]' in state["posted"].replace(b" ", b"")
    assert "Requested: Seasons 1-2" in client.get(r.headers["location"]).text


def test_season_page_without_a_tick_never_requests_everything(signed_in):
    client, state = signed_in
    r = client.post("/request", data={"tmdb_id": "95396", "media_type": "tv", "pick": "1"})
    assert r.status_code == 400 and "at least one season" in r.text
    assert not [c for c in state["calls"] if c[0] == "POST"]
    assert client.get("/title/tv/abc").status_code == 400
    assert client.get("/title/person/1").status_code == 400


def test_discover_and_title_page(signed_in):
    client, state = signed_in
    body = client.get("/discover").text
    assert "Trending now" in body and "/genre/comedy" in body and "image.tmdb.org" in body
    state["tv"] = {
        "name": "Severance",
        "overview": "Work.",
        "posterPath": "//evil.example/x.jpg",
        "genres": [{"name": "Drama"}],
        "voteAverage": 8.4,
    }
    page = client.get("/title/tv/95396").text
    assert "Severance" in page and "Drama" in page and "8.4" in page and 'action="/request"' in page
    assert "evil.example" not in page  # only plain TMDB paths become images


def test_requests_link_to_their_page_and_refresh_themselves(signed_in):
    client, _ = signed_in
    body = client.get("/requests").text
    assert 'href="/title/movie/1"' in body and "data-live" in body
    assert '<script src="/static/app.js?v=' in body
    assert client.get("/static/app.js").status_code == 200


def test_title_page_shows_download_progress_or_why_there_is_none(signed_in):
    client, state = signed_in
    state["tv"] = {"name": "Severance", "mediaInfo": {"status": 3}}
    body = client.get("/title/tv/95396").text
    assert "Looking for a download" in body and "a few minutes" in body
    download = {"size": 1000, "sizeLeft": 250, "status": "downloading", "timeLeft": "01:30:00"}
    state["tv"]["mediaInfo"]["downloadStatus"] = [download]
    body = client.get("/title/tv/95396").text
    assert "75%" in body and "Looking for a download" not in body


def test_search_page_has_one_visible_search_box(signed_in):
    client, _ = signed_in
    assert client.get("/search", params={"q": "dune"}).text.count('type="search"') == 1


def test_icon_is_the_only_file_open_without_a_cookie(client):
    assert client.get("/static/icon.png").headers["content-type"] == "image/png"
    for path in ("/static/style.css", "/static/app.js", "/static/icon.png/", "/static/"):
        assert client.get(path).status_code == 404


def test_dutch_title_page_has_a_dutch_description_and_the_library_title(signed_in):
    client, state = signed_in
    state["tv"] = {"name": "Severance", "overview": "Work.", "genres": [{"name": "Drama"}]}
    client.get("/title/tv/95396", headers={"accept-language": "nl"})
    details = [c for c in state["calls"] if c[1] == "/api/v1/tv/95396"]
    assert sorted(c[2].get("language", "") for c in details) == ["", "nl"]
    client.get("/title/tv/95396")
    assert len([c for c in state["calls"] if c[1] == "/api/v1/tv/95396"]) == 3


def test_series_button_says_all_seasons(signed_in):
    client, state = signed_in
    one = [{"seasonNumber": 1, "episodeCount": 9}]
    state["tv"] = {"name": "Severance", "seasons": one}
    assert (
        "all" not in client.get("/title/tv/95396").text.split("detail-action")[1].split("form>")[0]
    )
    state["tv"]["seasons"] = one + [{"seasonNumber": 2, "episodeCount": 9}]
    assert "Request all 2 seasons" in client.get("/title/tv/95396").text


def test_browsers_keep_static_files_but_only_theirs(signed_in):
    """Kept for good under an address that changes with the file, and never in Cloudflare's cache."""
    client, _ = signed_in
    address = re.search(r"/static/style\.css\?v=\w+", client.get("/discover").text)[0]
    kept = client.get(address).headers["cache-control"]
    assert "immutable" in kept and "private" in kept
    assert client.get("/static/style.css").headers["cache-control"] == "no-store"
    assert client.get("/static/style.css?v=old").headers["cache-control"] == "no-store"
    client.cookies.clear()
    locked = client.get(address)
    assert locked.status_code == 404 and locked.headers["cache-control"] == "no-store"
