"""Cancelling and deleting: who may do it, and that nothing else is ever touched."""

import json

import httpx
import pytest

from app.clients.arr import ArrClient
from app.clients.seerr import SeerrAdmin, SeerrClient
from app.main import app
from app.models import AuditEvent, User
from app.services import removal
from app.web.deps import Keys, get_keys, get_seerr
from app.web.routes import manage
from tests.test_pages import signed_in  # noqa: F401  (fixture)

FILM, SHOW = 693134, 1399


class World:
    """Seerr, Radarr and Sonarr with one unfinished film and one series."""

    def __init__(self):
        self.did = []
        self.requests = {
            40: self.req(40, 7, "movie", FILM, 3),
            41: self.req(41, 8, "movie", FILM, 3),  # someone else's, same film
            42: self.req(42, 7, "tv", SHOW, 4, [2]),
        }
        self.permissions = 160
        self.movie = {"id": 125, "tmdbId": FILM, "hasFile": False}
        self.series = {
            "id": 1,
            "tmdbId": SHOW,
            "seasons": [self.season(1, True, 9), self.season(2, True, 3), self.season(3, False, 0)],
        }
        self.queue = [
            {"id": 900, "movieId": 125, "downloadId": "A"},
            {"id": 901, "movieId": 999, "downloadId": "B"},
            {"id": 910, "seriesId": 1, "seasonNumber": 2, "downloadId": "C"},
            {"id": 911, "seriesId": 1, "seasonNumber": 1, "downloadId": "D"},
            {"id": 912, "seriesId": 1, "seasonNumber": 2, "downloadId": "D"},
        ]
        self.arr_down = False

    @staticmethod
    def season(n, monitored, files):
        stats = {"episodeFileCount": files, "totalEpisodeCount": 9}
        return {"seasonNumber": n, "monitored": monitored, "statistics": stats}

    @staticmethod
    def req(i, owner, kind, tmdb, media_status, seasons=()):
        return {
            "id": i,
            "status": 2,
            "type": kind,
            "requestedBy": {"id": owner},
            "seasons": [{"seasonNumber": n} for n in seasons],
            "media": {"id": 98, "tmdbId": tmdb, "status": media_status},
        }

    def seerr(self, q: httpx.Request) -> httpx.Response:
        path, admin = q.url.path.removeprefix("/api/v1"), "x-api-key" in q.headers
        if path.startswith("/service/"):
            return httpx.Response(404)
        if q.method == "DELETE":
            assert admin
            self.did.append(("seerr", path))
            return httpx.Response(204)
        if path == "/auth/me":
            return httpx.Response(200, json={"id": 7, "permissions": self.permissions})
        if path.startswith("/request/"):
            found = self.requests.get(int(path.rsplit("/", 1)[1]))
            return httpx.Response(200, json=found) if found else httpx.Response(404)
        if path == "/request":
            return httpx.Response(200, json={"results": [self.requests[40]]})
        kind = "movie" if path.startswith("/movie/") else "tv"
        if path.endswith("/recommendations"):
            return httpx.Response(200, json={"results": []})
        mine = [r for r in self.requests.values() if r["type"] == kind]
        status = mine[0]["media"]["status"] if mine else 5
        info = {"id": 98, "status": status, "requests": mine}
        return httpx.Response(200, json={"title": "Film", "name": "Show", "mediaInfo": info})

    def arr(self, kind):
        def handler(q: httpx.Request) -> httpx.Response:
            assert q.headers["x-api-key"] == "k"
            if self.arr_down:
                return httpx.Response(500)
            path = q.url.path.removeprefix("/api/v3")
            if q.method == "GET" and path == "/queue/details":
                return httpx.Response(200, json=self.queue)  # as if the filter was ignored
            if q.method == "GET":
                item = self.movie if kind == "movie" else self.series
                return httpx.Response(200, json=[{"id": 5, "tmdbId": 5}] + ([item] if item else []))
            body = json.loads(q.content) if q.content else None
            self.did.append((kind, q.method, path, dict(q.url.params), body))
            return httpx.Response(200, json={})

        return ArrClient("http://arr.test", "k", kind, httpx.MockTransport(handler))


@pytest.fixture
def world(signed_in, monkeypatch):  # noqa: F811
    w = World()
    transport = httpx.MockTransport(w.seerr)
    keys = Keys(SeerrAdmin("http://seerr.test", "k", transport), w.arr("movie"), w.arr("series"))
    app.dependency_overrides[get_seerr] = lambda: SeerrClient("http://seerr.test", transport)
    app.dependency_overrides[get_keys] = lambda: keys
    monkeypatch.setattr(manage, "_forget_later", lambda *a: None)
    w.client, w.keys = signed_in[0], keys
    return w


def post(world, path):
    return world.client.post(path, follow_redirects=False)


def test_cancel_asks_first_and_changes_nothing(world):
    body = world.client.get("/requests/40/remove").text
    assert "Cancel this request?" in body and "Film" in body and world.did == []


def test_cancel_stops_the_download_and_the_film(world):
    del world.requests[41]
    r = post(world, "/requests/40/remove")
    assert r.headers["location"] == "/requests?done=cancelled"
    stop, remove, request = world.did
    assert stop[1:3] == ("DELETE", "/queue/bulk") and stop[4] == {"ids": [900]}
    assert stop[3]["removeFromClient"] == "true"
    assert remove[1:4] == ("DELETE", "/movie/125", {"deleteFiles": "false"})
    assert request == ("seerr", "/api/v1/request/40".removeprefix("/api/v1"))


def test_film_someone_else_wants_keeps_downloading(world):
    assert post(world, "/requests/40/remove").status_code == 303
    assert world.did == [("seerr", "/request/40")]


@pytest.mark.parametrize("method", ["get", "post"])
def test_not_someone_elses_request(world, method):
    world.permissions = 2  # not even an administrator
    r = getattr(world.client, method)("/requests/41/remove")
    assert r.status_code == 403 and world.did == []


def test_ready_film_only_leaves_the_list(world):
    world.requests[40]["media"]["status"] = 5
    assert "still watch it" in world.client.get("/requests/40/remove").text
    assert post(world, "/requests/40/remove").headers["location"].endswith("removed")
    assert world.did == [("seerr", "/request/40")]


def test_finished_film_that_jellyfin_does_not_have_yet_is_kept(world):
    del world.requests[41]
    world.movie["hasFile"] = True
    post(world, "/requests/40/remove")
    assert world.did == [("seerr", "/request/40")]


def test_cancel_season_keeps_the_rest(world):
    post(world, "/requests/42/remove")
    stop, save, _ = world.did
    assert stop[4] == {"ids": [910]}  # 912 shares its torrent with season 1
    assert save[1] == "PUT"
    assert [s["monitored"] for s in save[4]["seasons"]] == [True, False, False]


def test_series_without_any_file_is_taken_out():
    w = World()
    w.series["seasons"] = [w.season(1, True, 0), w.season(2, True, 0)]
    removal.stop_seasons(w.arr("series"), SHOW, {1, 2})
    assert w.did[-1][1:4] == ("DELETE", "/series/1", {"deleteFiles": "false"})


def test_failure_keeps_the_request_so_it_can_be_tried_again(world):
    del world.requests[41]
    world.arr_down = True
    assert post(world, "/requests/40/remove").status_code == 503 and world.did == []


def make_admin(db):
    db.query(User).one().is_admin = True
    db.commit()


def test_only_an_administrator_deletes(world, db):
    path = f"/title/movie/{FILM}/delete"
    world.permissions = 2
    assert post(world, path).status_code == 403  # administrator in Seerr only
    make_admin(db)
    world.permissions = 160
    assert post(world, path).status_code == 403  # administrator in Scopeo only
    assert world.client.get(path).status_code == 403 and world.did == []


def test_delete(world, db):
    make_admin(db)
    world.permissions = 2
    path = f"/title/movie/{FILM}/delete"
    assert "cannot be undone" in world.client.get(path).text and world.did == []
    assert post(world, path).headers["location"] == "/requests?done=deleted"
    assert world.did[1][1:4] == ("DELETE", "/movie/125", {"deleteFiles": "true"})
    assert world.did[2] == ("seerr", "/media/98")
    assert db.query(AuditEvent).filter_by(event="title_deleted").count() == 1


def test_delete_of_an_unknown_title_touches_nothing(world, db):
    make_admin(db)
    world.permissions, world.movie = 2, None
    assert post(world, f"/title/movie/{FILM}/delete").status_code == 409 and world.did == []


def test_other_sites_cannot_post(world):
    r = world.client.post("/requests/40/remove", headers={"origin": "https://evil.example"})
    assert r.status_code == 404 and world.did == []


def test_buttons(world, db):
    assert "/requests/40/remove" in world.client.get("/requests").text
    title = f"/title/movie/{FILM}"
    assert "/requests/40/remove" in world.client.get(title).text
    world.requests[40]["media"]["status"] = 5
    assert title + "/delete" not in world.client.get(title).text
    make_admin(db)
    assert title + "/delete" in world.client.get(title).text


def test_no_buttons_without_the_keys(world, db):
    make_admin(db)
    app.dependency_overrides[get_keys] = lambda: None
    assert "/remove" not in world.client.get("/requests").text
    assert post(world, "/requests/40/remove").status_code == 404
    assert post(world, f"/title/movie/{FILM}/delete").status_code == 404 and world.did == []


def test_language_switch(signed_in):  # noqa: F811
    client, _ = signed_in
    assert "Discover" in client.get("/discover").text
    r = client.post(
        "/language", data={"to": "nl", "back": "/search?q=dune"}, follow_redirects=False
    )
    assert r.headers["location"] == "/search?q=dune"
    assert "Ontdekken" in client.get("/discover", headers={"accept-language": "en"}).text
    for bad in ("//evil.example", "https://evil.example", "/\\evil.example"):
        r = client.post("/language", data={"to": "en", "back": bad}, follow_redirects=False)
        assert r.headers["location"] == "/"


def test_account_page(signed_in):  # noqa: F811
    client, _ = signed_in
    body = client.get("/account").text
    assert "dad" in body and "This device" in body and "Sign out" in body
    assert "2 requests, 1 downloading" in body


def test_icon_under_the_names_iphones_try(client):
    for path in ("/static/icon.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
        for method in ("get", "head"):
            r = getattr(client, method)(path)
            assert (r.status_code, r.headers["content-type"]) == (200, "image/png")
    assert "apple-touch-icon" in client.get("/").text


def test_cancel_page_of_a_request_that_is_gone(world):
    """Going back to it after cancelling: just the list, no error."""
    r = world.client.get("/requests/9999/remove", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/requests")
    assert world.did == []
