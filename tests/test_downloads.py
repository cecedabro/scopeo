"""What is shown and written down while something downloads (services/downloads.py)."""

import httpx
import pytest

from app import cli
from app.clients.arr import ArrClient, ArrError
from app.clients.types import MyRequest
from app.db import SessionLocal
from app.main import app
from app.models import DownloadEvent, User
from app.services import downloads, labels
from app.services.downloads import Watcher, raw_state
from app.web.deps import get_watcher
from tests.test_pages import signed_in  # noqa: F401  (fixture)

STALLED = "The download is stalled with no connections"
MB = 1024 * 1024


class Arr:
    def __init__(self):
        self.records, self.down, self.end, self.refreshed = [], False, ("imported", ""), 0

    def queue(self):
        if self.down:
            raise ArrError("down")
        return self.records

    def refresh_downloads(self):
        self.refreshed += 1

    def outcome(self, _key):
        return self.end


class World:
    def __init__(self):
        self.now, self.arr = 1000.0, Arr()
        self.watcher = self.new()

    def new(self):
        return Watcher({"movie": self.arr}, SessionLocal, lambda: self.now)

    def see(self, status="downloading", left=1000 * MB, after=2.0, **more):
        self.now += after
        rec = {"id": 1, "downloadId": "ABC", "title": "Control.1080p", "status": status}
        rec |= {"size": 1000 * MB, "sizeleft": left, "movie": {"tmdbId": 5708, "title": "Control"}}
        self.arr.records = [rec | more]
        self.watcher.look()
        return self.watcher.entries("movie", 5708)[0]

    def stalled(self, **kw):
        return self.see("warning", errorMessage=STALLED, **kw)

    @staticmethod
    def steps():
        with SessionLocal() as db:
            return [e.state for e in downloads.history(db, "movie", 5708)]


@pytest.fixture
def world():
    return World()


@pytest.mark.parametrize(
    "rec,state",
    [
        ({"status": "warning", "errorMessage": STALLED}, "connecting"),
        ({"status": "queued", "errorMessage": "qBittorrent is downloading metadata"}, "connecting"),
        ({"status": "warning", "errorMessage": "qBittorrent is reporting an error"}, "problem"),
        ({"status": "downloading"}, "downloading"),
        ({"status": "paused"}, "waiting"),
        ({"status": "completed", "trackedDownloadState": "importPending"}, "importing"),
        ({"status": "completed", "trackedDownloadState": "importBlocked"}, "problem"),
        ({"status": "downloadClientUnavailable"}, "problem"),
        ({}, "waiting"),
    ],
)
def test_state(rec, state):
    assert raw_state(rec)[0] == state


def test_new_torrent_is_never_a_problem(world):
    assert world.stalled()["state"] == "connecting"
    assert world.see()["state"] == "downloading"
    assert world.steps() == ["found", "connecting", "downloading"]


def test_short_stall_does_not_show(world):
    world.see()
    assert world.stalled()["state"] == "downloading"
    assert world.see()["state"] == "downloading"
    world.stalled()
    assert world.stalled(after=31)["state"] == "connecting"
    assert world.steps() == ["found", "downloading", "connecting"]


def test_real_problem_shows_after_a_minute_with_the_reason(world):
    bad = {"status": "warning", "errorMessage": "qBittorrent is reporting an error"}
    assert world.see(**bad)["state"] == "waiting"
    assert world.see(**bad, after=30)["state"] == "waiting"
    assert world.see(**bad, after=31)["state"] == "problem"
    with SessionLocal() as db:
        assert downloads.history(db, "movie", 5708)[-1].detail == bad["errorMessage"]


def test_speed(world):
    assert world.see(left=1000 * MB)["speed"] is None
    for i in range(1, 6):
        entry = world.see(left=(1000 - 6 * i) * MB)
    assert entry["speed"] == 3 * MB
    for _ in range(20):
        entry = world.see(left=970 * MB)
    assert entry["speed"] == 0


def test_waiting_does_not_lower_the_speed(world):
    for _ in range(8):
        world.stalled()
    assert world.see(left=994 * MB)["speed"] is None
    assert world.see(left=988 * MB)["speed"] == 3 * MB


def test_end(world):
    world.see()
    world.arr.records = []
    world.now += 5
    world.watcher.look()
    assert world.watcher.entries("movie", 5708) == () and world.steps()[-1] == "downloading"
    world.now += 20
    world.watcher.look()
    assert world.steps()[-1] == "imported"


def test_restart_goes_on_where_it_was(world):
    world.see()
    world.watcher = world.new()
    world.watcher.resume()
    world.see()
    assert world.steps() == ["found", "downloading"]
    world.watcher = world.new()  # and what ended meanwhile gets its end
    world.watcher.resume()
    world.arr.records = []
    world.now += 25
    world.watcher.look()
    assert world.steps()[-1] == "imported"


def test_season_in_one_torrent_counts_once(world):
    rec = {"downloadId": "S", "size": 10, "sizeleft": 5, "status": "downloading"}
    rec["series"] = {"tmdbId": 9, "title": "Show"}
    world.arr.records = [rec | {"id": i} for i in range(8)]
    watcher = Watcher({"tv": world.arr}, SessionLocal, lambda: world.now)
    watcher.look()
    assert len(watcher.entries("tv", 9)) == 1


def test_old_data_is_not_used(world):
    assert world.watcher.entries("movie", 5708) is None
    world.see()
    world.arr.down = True
    world.now += 31
    world.watcher.look()
    assert world.watcher.entries("movie", 5708) is None


def test_asks_qbittorrent_only_while_watched(world):
    world.see()
    assert world.arr.refreshed == 0
    world.watcher.watch()
    world.see()
    assert world.arr.refreshed == 1
    world.see(after=60)
    assert world.arr.refreshed == 1


def test_row():
    def row(**entry):
        base = {"size": 1000 * MB, "sizeLeft": 900 * MB, "timeLeft": "00:05:00"}
        return labels.merge_rows([MyRequest(1, 2, "movie", 2, 3, (base | entry,))], {2: "F"})[0]

    moving = row(state="downloading", speed=3 * MB)
    assert (moving.label, moving.speed) == ("Downloading", "3.0 MB/s")
    still = row(state="connecting", speed=None, quiet=True)
    assert (still.label, still.speed, still.eta, still.quiet) == ("Connecting", None, None, True)


def test_pages(signed_in, world, db):  # noqa: F811
    client, _ = signed_in
    app.dependency_overrides[get_watcher] = lambda: world.watcher
    assert client.get("/requests").status_code == 200  # without fresh data: as Seerr says
    client.post("/request", data={"tmdb_id": "1", "media_type": "movie"})
    assert db.query(DownloadEvent).filter_by(state="requested", detail="dad").count() == 1
    title = "/title/movie/1"
    assert "What happened" not in client.get(title).text  # for administrators
    db.query(User).one().is_admin = True
    db.commit()
    assert "What happened" in client.get(title).text


def test_history_command(world, capsys):
    world.stalled()
    assert cli.main(["history", "contr"]) == 0
    out = capsys.readouterr().out
    assert "found" in out and STALLED in out
    cli.main(["history", "something else"])
    assert capsys.readouterr().out == ""


def test_client():
    def answer(q: httpx.Request) -> httpx.Response:
        if q.url.path == "/api/v3/history":
            mine = {"downloadId": "A", "eventType": "downloadFolderImported"}
            other = {"downloadId": "B", "eventType": "downloadFailed"}
            return httpx.Response(200, json={"records": [other, mine]})
        assert q.url.params["includeSeries"] == "true"
        return httpx.Response(200, json={"records": [{"id": 1}]})

    arr = ArrClient("http://arr.test", "k", "series", httpx.MockTransport(answer))
    assert arr.queue() == [{"id": 1}]
    assert arr.outcome("A") == ("imported", "") and arr.outcome("C") == ("gone", "")


def test_the_bar_gets_more_than_whole_percents():
    from app.services.progress import exact_percent

    assert exact_percent(3, 2) == 33.33
    assert (
        exact_percent(0, 0) == 0 and exact_percent(100, 150) == 0 and exact_percent(100, -5) == 100
    )
