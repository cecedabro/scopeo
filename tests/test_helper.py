"""The film helper: who may use it, what its service may look up, and what of its answers reaches the page."""

import asyncio
import json
import threading
import time
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app import internal
from app.config import get_settings
from app.main import app
from app.models import AuditEvent, CinemaFilm, Device, DownloadEvent, User
from app.services import helper, helper_films
from app.web.deps import get_seerr
from app.web.routes import helper as routes
from tests.test_pages import build_seerr, signed_in  # noqa: F401  (fixture)

ASK, SWITCH, LOOKUP = "a" * 32, "s" * 32, "l" * 32
FILM = {"id": 5, "title": "Atonement", "releaseDate": "2007-09-07", "runtime": 123}
FILM |= {"genres": [{"id": 18, "name": "Drama"}], "overview": "x" * 500, "voteAverage": 7.75}


class Service:
    """The helper's service. `lines` is what it answers; `during` runs while it is answering."""

    def __init__(self):
        self.asked, self.switched, self.lines, self.during = [], [], [{"type": "done"}], None
        self.switch = httpx.Response(200, json={"ok": True})
        self.down, self.body = False, None

    def ask(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("off")
        assert request.headers["authorization"] == f"Bearer {ASK}"
        self.asked.append(json.loads(request.content))
        if self.during:
            self.during(self.asked[-1]["conversation"])
        if self.body:
            return httpx.Response(200, content=self.body())
        body = "".join(json.dumps(x) + "\n" if isinstance(x, dict) else x for x in self.lines)
        return httpx.Response(200, content=body.encode())

    def take(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {SWITCH}"
        self.switched.append(json.loads(request.content))
        return self.switch


@pytest.fixture
def world(signed_in, db, monkeypatch):  # noqa: F811
    client, state = signed_in
    settings = get_settings()
    for name, value in {
        "helper_ask_url": "http://helper.test/ask",
        "helper_ask_key": ASK,
        "helper_switch_url": "http://helper.test/switch",
        "helper_switch_key": SWITCH,
        "helper_lookup_key": LOOKUP,
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(routes, "conversations", talks := helper.Conversations())
    monkeypatch.setattr(internal, "conversations", talks)
    helper_films._FACTS.clear()
    db.query(User).update({"is_admin": True})
    db.commit()
    state |= {"permissions": 2, "service": Service(), "media": 3}
    plain = build_seerr(state)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/auth/me":
            return httpx.Response(200, json={"id": 7, "permissions": state["permissions"]})
        if path == "/api/v1/movie/5":
            info = {"mediaInfo": {"status": state["media"]}} if state["media"] else {}
            return httpx.Response(200, json=FILM | info)
        return plain._transport.handler(request)

    from app.clients.seerr import SeerrClient

    seerr = SeerrClient("http://seerr.test", transport=httpx.MockTransport(handler))
    service = state["service"]
    for target in (app, internal.app):
        target.dependency_overrides[get_seerr] = lambda: seerr
    app.dependency_overrides[routes.get_service] = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(service.ask)
    )
    app.dependency_overrides[routes.get_switcher] = lambda: httpx.Client(
        transport=httpx.MockTransport(service.take)
    )
    yield client, state, service
    internal.app.dependency_overrides.clear()


def ask(client, text="Waarom duurt dit zo lang?", about="movie-5", conversation=""):
    form = {"text": text, "about": about, "conversation": conversation}
    r = client.post("/helper/ask", data=form)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(e.removeprefix("data: ")) for e in r.text.split("\n\n") if e]


def look(what, conversation, key=LOOKUP, **more):
    door = TestClient(internal.app)
    return door.post(
        f"/internal/assistant/{what}",
        json={"conversation": conversation} | more,
        headers={"Authorization": f"Bearer {key}"},
    )


def copies(*ids, **more):
    items = [{"copy_id": i, "quality": "1080p", "size": 8 * 10**9, "sharers": 40} for i in ids]
    title = {"media_type": "movie", "tmdb_id": 5}
    return {"type": "facts", "kind": "copies", **title, "items": items} | more


# --- who ---
def test_without_all_settings_there_is_no_helper(world, monkeypatch):
    client, _, _ = world
    assert "data-helper" in client.get("/discover").text
    monkeypatch.setattr(get_settings(), "helper_lookup_key", "short")
    assert "helper" not in client.get("/discover").text


def test_someone_who_is_no_administrator_never_gets_it(world, db):
    client, _, service = world
    db.query(User).update({"is_admin": False})
    db.commit()
    assert "helper" not in client.get("/discover").text
    assert ask(client)[0]["type"] == "error" and not service.asked


def test_administrator_here_but_not_in_seerr_is_refused(world):
    client, state, service = world
    state["permissions"] = 32
    assert [e["type"] for e in ask(client)] == ["error"] and not service.asked


# --- asking ---
def test_the_page_knows_which_film_it_is_about(world):
    client, _, _ = world
    page = client.get("/title/movie/5").text
    assert 'data-about="movie-5" data-name="Atonement" data-label="Ask about this"' in page
    assert "Is there a better copy?" in page and "What shall we watch tonight?" not in page
    page = client.get("/discover").text
    assert 'data-about=""' in page and "What shall we watch tonight?" in page
    # what changes with the page is inside <main>, the conversation is not
    assert page.index("data-helper-page") < page.index("</main>") < page.index('class="talk"')


def test_the_old_page_leads_to_the_title(world):
    client, _, _ = world
    for old, new in (("?about=movie-5", "/title/movie/5"), ("", "/"), ("?about=//evil.test", "/")):
        r = client.get(f"/helper{old}", follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (303, new)


def test_a_question_goes_out_without_anything_about_the_person(world):
    client, _, service = world
    service.lines = [
        {"type": "status", "text": "Kijkt"},
        {"type": "text", "delta": "Er is "},
        {"type": "text", "delta": "<b>niemand</b>."},
        {"type": "done"},
    ]
    events = ask(client)
    assert [e["type"] for e in events] == ["conversation", "status", "text", "text", "done"]
    sent = service.asked[0]
    assert set(sent) == {"conversation", "language", "messages", "page"}
    assert sent["page"] == {
        "media_type": "movie",
        "tmdb_id": 5,
        "title": "Atonement",
        "year": 2007,
        "state": "requested",
    }
    ask(client, "En nu?", conversation=events[0]["id"])
    assert [m["role"] for m in service.asked[1]["messages"]] == ["user", "assistant", "user"]
    assert service.asked[1]["messages"][1]["text"] == "Er is <b>niemand</b>."


def test_at_most_six_messages_of_a_limited_length(world):
    client, _, service = world
    service.lines = [{"type": "text", "delta": "y" * 5000}, {"type": "done"}]
    key = ""
    for _ in range(5):
        key = ask(client, "x" * 3000, conversation=key)[0]["id"]
    messages = service.asked[-1]["messages"]
    assert len(messages) == 6 and messages[-1]["role"] == "user"
    assert max(len(m["text"]) for m in messages) == 1500


@pytest.mark.parametrize("lines", [[], [{"type": "text", "delta": "Half"}], ["no json\n", "[1]\n"]])
def test_an_answer_that_stops_halfway_ends_with_an_error(world, lines):
    client, _, service = world
    service.lines = lines
    assert ask(client)[-1]["type"] == "error"


def test_the_service_being_off_is_said_and_the_next_question_works(world):
    client, _, service = world
    service.down = True
    events = ask(client)
    assert "cannot be reached" in events[-1]["text"]
    service.down = False
    assert ask(client, conversation=events[0]["id"])[-1]["type"] == "done"
    assert len(service.asked[0]["messages"]) == 1  # the failed question is not repeated


def test_too_many_questions_in_an_hour(world, monkeypatch):
    client, _, service = world
    monkeypatch.setattr(helper, "PER_HOUR", 2)
    ask(client), ask(client)
    assert ask(client)[0]["type"] == "error" and len(service.asked) == 2


# --- what reaches the page ---
def test_only_titles_that_we_gave_are_shown_and_not_the_one_asked_about(world):
    client, _, service = world
    items = [{"media_type": "movie", "tmdb_id": n, "title": "<script>"} for n in (5, 1, 2)]
    service.lines = [
        {"type": "titles", "items": [*items, "x"]},
        {"type": "proposal", "action": "request", "media_type": "movie", "tmdb_id": 3},
        {"type": "done"},
    ]
    assert [e["type"] for e in ask(client)] == ["conversation", "done"]
    service.during = lambda key: look("films", key, kind="search", words="dune")
    parts = [e["html"] for e in ask(client) if e["type"] == "part"]
    assert len(parts) == 1
    assert "/title/movie/1" in parts[0] and "Dune 2" in parts[0]
    assert "/title/movie/5" not in parts[0] and "script" not in parts[0]


def test_a_request_is_our_own_form_and_not_for_what_is_already_asked(world):
    client, state, service = world
    service.lines = [
        {"type": "proposal", "action": "request", "media_type": "movie", "tmdb_id": 5},
        {"type": "done"},
    ]
    assert [e["type"] for e in ask(client)] == ["conversation", "done"]
    state["media"] = None
    html = ask(client)[1]["html"]
    assert 'action="/request"' in html and 'value="5"' in html and "posted" not in state


def test_numbers_come_from_the_facts_and_bad_ones_are_left_out(world):
    client, _, service = world
    load = {"percent": 2, "speed": 45000, "sharers": 3, "sharers_listed": 27, "size": 4 * 10**9}
    bad = copies("ok_copy_1", "<b>")
    bad["items"].append({"copy_id": "ok_copy_2", "quality": "<i>", "size": "1", "sharers": 2})
    service.lines = [
        {"type": "facts", "kind": "download", "media_type": "movie", "tmdb_id": 5}
        | {"items": [load | {"seconds_left": 7200}]},
        bad,
        {"type": "done"},
    ]
    download, other = [e["html"] for e in ask(client) if e["type"] == "part"]
    assert "2% of" in download and "connected to 3 of 27 sharers" in download
    assert other.count("<form") == 1 and "ok_copy_1" in other and "&lt;" not in other


# --- another copy ---
def switch(client, copy="ok_copy_1", tmdb="5"):
    form = {"copy_id": copy, "media_type": "movie", "tmdb_id": tmdb}
    return client.post("/helper/switch", data=form, follow_redirects=False)


def test_a_copy_that_was_offered_can_be_taken_and_is_written_down(world, db):
    client, _, service = world
    service.lines = [copies("ok_copy_1"), {"type": "done"}]
    ask(client)
    assert not service.switched  # asking alone changes nothing
    r = switch(client)
    assert r.status_code == 303 and r.headers["location"] == "/title/movie/5"
    assert service.switched == [{"copy_id": "ok_copy_1", "media_type": "movie", "tmdb_id": 5}]
    assert db.query(AuditEvent).filter_by(event="copy_switched").count() == 1
    step = db.query(DownloadEvent).filter_by(state="switched").one()
    assert step.detail.startswith("dad, 1080p")
    assert "Another copy chosen" in client.get("/title/movie/5").text


def test_a_copy_that_was_not_offered_for_this_title_is_refused(world, db):
    client, state, service = world
    service.lines = [copies("ok_copy_1"), {"type": "done"}]
    ask(client)
    assert switch(client, "other_copy").status_code == 409
    assert switch(client, tmdb="1").status_code == 409
    state["permissions"] = 32
    assert switch(client).status_code == 403
    state["permissions"] = 2
    db.query(User).update({"is_admin": False})
    db.commit()
    assert switch(client).status_code == 403
    assert not service.switched


def test_a_refused_switch_says_why_in_our_own_words(world, db):
    client, _, service = world
    service.lines = [copies("ok_copy_1"), {"type": "done"}]
    ask(client)
    service.switch = httpx.Response(409, json={"code": "too_often", "text": {"en": "<b>x"}})
    r = switch(client)
    assert r.status_code == 409 and "twice today" in r.text
    service.switch = httpx.Response(500, text="boom")
    assert "did not work" in switch(client).text
    assert db.query(DownloadEvent).count() == 0


def test_an_offer_ends_after_ten_minutes_and_is_only_for_that_device():
    now = [0.0]
    talks = helper.Conversations(lambda: now[0])
    talk = talks.begin("", 1, 1, "x")
    talks.offer(talk, "copy", "movie", 5, "1080p")
    assert talks.offered(1, "copy", "movie", 5) == "1080p"
    assert talks.offered(2, "copy", "movie", 5) is None
    now[0] = 601
    assert talks.offered(1, "copy", "movie", 5) is None


# --- the door for the service ---
def test_the_door_needs_the_key_and_a_question_that_is_being_answered(world):
    client, _, service = world
    seen = {}

    def during(key):
        seen["key"] = key
        seen["wrong"] = look("requests", key, key="x" * 32).status_code
        seen["other"] = look("requests", "z" * 32).status_code
        seen["right"] = look("requests", key)

    service.during = during
    ask(client)
    assert (seen["wrong"], seen["other"], seen["right"].status_code) == (403, 404, 200)
    rows = seen["right"].json()["rows"]
    assert [(r["title"], r["state"]) for r in rows] == [
        ("Dune", "requested"),
        ("Dune 2", "requested"),
    ]
    assert look("requests", seen["key"]).status_code == 404  # the answer has been given
    assert client.post("/internal/assistant/requests", json={}).status_code == 404  # public side


def test_a_person_who_lost_access_cannot_be_looked_up(world, db):
    client, _, service = world
    seen = []

    def during(key):
        db.query(Device).update({"seerr_session": None})
        db.commit()
        seen.append(look("mine", key, media_type="movie", tmdb_id=5).status_code)

    service.during = during
    ask(client)
    assert seen == [404]


def test_looking_for_films(world, db):
    client, state, service = world
    db.add(CinemaFilm(slug="a", title="A", position=0, tmdb_id=5))
    db.commit()
    got = {}

    def during(key):
        for kind in ("new", "popular", "best", "cinema", "search", "library"):
            r = look("films", key, kind=kind, words="dune" if kind == "search" else "", genre="")
            got[kind] = r.json()["rows"]
        got["similar"] = look("films", key, kind="similar", media_type="movie", tmdb_id=5).json()
        got["thriller"] = look("films", key, kind="popular", genre="thriller").json()["rows"]
        got["mine"] = look("mine", key, media_type="movie", tmdb_id=1).json()
        got["bad"] = look("films", key, kind="everything").status_code
        sixties = {"language": "french", "from_year": 1960, "to_year": 1969, "only": "movie"}
        got["french"] = look("films", key, kind="best", **sixties).json()["rows"]
        got["klingon"] = look("films", key, kind="best", language="klingon").status_code
        state["mode"] = "down"
        got["down"] = look("films", key, kind="new").status_code
        state.pop("mode")

    service.during = during
    ask(client)
    assert [r["title"] for r in got["search"]] == ["Dune", "Dune 2"]
    assert [r["state"] for r in got["search"]] == ["none", "here"]
    film = got["cinema"][0]
    assert (film["title"], film["runtime"], film["genres"], film["score"]) == (
        "Atonement",
        123,
        "drama",
        "7.8",
    )
    assert len(film["overview"]) == 200
    assert [r["title"] for r in got["library"]] == ["Dune 2"]
    assert got["similar"]["rows"] and got["thriller"] and got["mine"] == {"mine": True}
    assert (got["bad"], got["down"]) == (422, 503)
    asked = [c[2] for c in state["calls"] if c[1].startswith("/api/v1/discover/")]
    assert any(p.get("genre") == "53" for p in asked)
    assert got["french"] and got["klingon"] == 422
    french = next(p for p in asked if p.get("language") == "fr")
    assert french["primaryReleaseDateGte"] == "1960-01-01"
    assert (
        french["primaryReleaseDateLte"] == "1969-12-31" and french["sortBy"] == "vote_average.desc"
    )
    assert any(p.get("primaryReleaseDateLte") == date.today().isoformat() for p in asked)


# --- the web, stop, and the steps ---
def test_sources_are_https_pages_with_their_real_host(world):
    client, _, service = world
    good = {"n": 1, "title": "Prizes", "url": "https://example.org/a"}
    bad = ["javascript:alert(1)", "http://example.org", "https://user@evil.test/", "https://", 5]
    items = [good, *({"n": 2, "title": "x", "url": u} for u in bad), good | {"n": 0}]
    service.lines = [{"type": "sources", "items": items}, {"type": "done"}]
    assert ask(client)[1] == {"type": "sources", "items": [good | {"host": "example.org"}]}


def test_the_page_can_tell_a_step_from_waiting(world):
    client, _, service = world
    codes = ("waiting", "find_films", "working")
    service.lines = [{"type": "status", "code": c, "text": c} for c in codes] + [{"type": "done"}]
    assert ask(client)[1:4] == [
        {"type": "status", "text": "waiting", "step": False},
        {"type": "status", "text": "find_films", "step": True},
        {"type": "alive"},
    ]


def test_stop_ends_the_answer_and_the_next_question_works(world, monkeypatch):
    client, _, service = world
    closed = []

    async def endless():
        try:
            yield b'{"type": "text", "delta": "Half"}\n'
            await asyncio.sleep(30)
        finally:
            closed.append(True)

    def during(key):
        # another device cannot stop it; this one can
        routes.conversations.stop(key, -1)
        assert not routes.conversations.answering(key).stopped
        threading.Timer(
            0.4, client.post, ("/helper/stop",), {"data": {"conversation": key}}
        ).start()

    service.during, service.body = during, endless
    began = time.monotonic()
    events = ask(client)
    assert [e["type"] for e in events] == ["conversation", "text", "stopped"]
    assert closed and time.monotonic() - began < 5
    service.during = service.body = None
    ask(client, "En nu?", conversation=events[0]["id"])
    assert [m["text"] for m in service.asked[1]["messages"]][1:] == ["Half", "En nu?"]


def test_stop_needs_someone_who_is_signed_in(world):
    client, _, _ = world
    assert client.post("/helper/stop", data={"conversation": "x"}).status_code == 204
    client.cookies.clear()
    assert client.post("/helper/stop", data={"conversation": "x"}).status_code != 204


# --- adding to the requests ---
def add(key, tmdb=1, **more):
    return look("add", key, media_type="movie", tmdb_id=tmdb, **more).json().get("code")


def test_a_film_is_added_as_this_person_and_marked_in_the_requests(world, db):
    client, state, service = world
    got = []

    def during(key):
        got.append(add(key))  # not looked up yet in this conversation
        look("films", key, kind="search", words="dune")
        got.extend([add(key), add(key), add(key, 5)])

    service.during = during
    service.lines = [
        {"type": "added", "media_type": "movie", "tmdb_id": 1},
        {
            "type": "added",
            "media_type": "movie",
            "tmdb_id": 2,
        },  # it was not, whatever the service says
        {"type": "titles", "items": [{"media_type": "movie", "tmdb_id": 1}]},
        {"type": "done"},
    ]
    parts = [e["html"] for e in ask(client) if e["type"] == "part"]
    assert got == ["unknown_film", "added", "already_requested", "already_requested"]
    assert len(parts) == 1 and "/requests/11/remove" in parts[0] and "Dune" in parts[0]
    assert json.loads(state["posted"])["mediaId"] == 1
    assert next(c for c in state["calls"] if c[0] == "POST" and c[1] == "/api/v1/request")[3]
    assert (
        db.query(AuditEvent).filter_by(event="helper_requested").one().detail == "11 movie 1 Dune"
    )
    assert db.query(DownloadEvent).one().state == "requested"
    assert "by-ai" not in client.get("/requests").text  # requests 9 and 10 were made by hand
    db.query(AuditEvent).filter_by(event="helper_requested").update({"detail": "10 movie 1 Dune"})
    db.commit()
    assert client.get("/requests").text.count('class="by-ai"') == 1


def test_adding_has_limits(world, monkeypatch):
    client, state, service = world
    got = []

    def during(key):
        look("films", key, kind="search", words="dune")
        monkeypatch.setattr(internal, "ADDS", 0)
        got.append(add(key))
        monkeypatch.setattr(internal, "ADDS", 5)
        state["mode"] = "quota"
        got.append(add(key))
        state.pop("mode")
        internal.conversations.answering(key).titles.add(("tv", 9))
        got.append(look("add", key, media_type="tv", tmdb_id=9).json()["code"])
        internal.conversations.answering(key).stopped = True
        got.append(add(key))

    service.during = during
    key = ask(client)[0]["id"]
    assert got == ["add_enough", "not_allowed", "which_season", "unknown_film"]
    assert look("add", key, media_type="movie", tmdb_id=1).status_code == 404  # the answer is over
    assert "posted" not in state


def test_the_next_question_knows_the_films_of_the_last_answer(world):
    client, _, service = world
    service.during = lambda key: look("films", key, kind="search", words="dune")
    service.lines = [
        {"type": "titles", "items": [{"media_type": "movie", "tmdb_id": n} for n in (1, 2)]},
        {"type": "done"},
    ]
    events = ask(client, about="")
    assert events[1]["html"].count("add-chip") == 1
    ask(client, "Voeg die toe", about="", conversation=events[0]["id"])
    assert [(f["title"], f["state"]) for f in service.asked[1]["named"]] == [
        ("Dune", "none"),
        ("Dune 2", "none"),
    ]
    assert "named" not in service.asked[0]
