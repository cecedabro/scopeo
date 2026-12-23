"""The list under the search box, and what a request says while Seerr has nothing to report."""

from datetime import UTC, datetime, timedelta

import pytest

from app.clients.types import Row, SearchResult
from app.services import suggest
from app.services.status import settle
from app.web.routes import suggest as route
from tests.test_pages import signed_in  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def nothing_known():
    route._Known.titles = []
    yield
    route._Known.titles = []


def title(i, name, dutch=None):
    return SearchResult(i, "movie", name, "2000", "", None, "requestable", dutch_title=dutch)


KNOWN = [
    title(1, "The Christmas Chronicles"),
    title(2, "Inception"),
    title(3, "Cars"),
    title(4, "Amélie"),
    title(5, "Black Book", "Zwartboek"),
    title(6, "Last Christmas"),
]


@pytest.mark.parametrize(
    "typed,ids",
    [
        ("c", [1, 3]),
        ("C", [1, 3]),
        ("chr", [1, 6]),
        ("the chr", [1]),
        ("amelie", [4]),
        ("zwart", [5]),
        ("?", []),
        ("x", []),
    ],
)
def test_matches(typed, ids):
    assert [r.tmdb_id for r in suggest.matches(KNOWN, typed)] == ids


def test_mix_takes_turns_without_repeats():
    a, b, c = title(1, "A"), title(2, "B"), title(3, "C")
    assert suggest.mix([a, b], [c, a]) == [a, c, b]


def test_one_letter_suggests_known_titles(signed_in):  # noqa: F811
    client, state = signed_in
    route._Known.titles, route._Known.loaded = KNOWN, float("inf")
    body = client.get("/suggest?q=c").text
    assert "Cars" in body and "Inception" not in body
    assert not [c for c in state["calls"] if c[1] == "/api/v1/search"]


def test_first_visit_fetches_the_known_titles(signed_in):  # noqa: F811
    client, _ = signed_in
    client.get("/discover")
    assert "Dune" in client.get("/suggest?q=d").text


def test_longer_text_also_searches(signed_in):  # noqa: F811
    client, state = signed_in
    route._Known.titles, route._Known.loaded = KNOWN, float("inf")
    assert "Dune" in client.get("/suggest?q=dune").text
    assert client.get("/suggest?q=").status_code == 204
    state["mode"] = "down"
    assert client.get("/suggest?q=zzz").status_code == 204


def test_typing_error_and_results_the_search_misses(signed_in, monkeypatch):  # noqa: F811
    client, _ = signed_in
    monkeypatch.setattr("tests.test_pages.SEARCH", {"results": [], "totalPages": 9})
    route._Known.titles, route._Known.loaded = KNOWN, float("inf")
    assert "Inception" in client.get("/suggest?q=inceptoin").text
    body = client.get("/search?q=chr").text
    assert "Last Christmas" in body and "Did you mean" not in body and "Show more" not in body


def test_suggestions_need_a_known_device(client):
    assert client.get("/suggest?q=c").status_code == 404


def row(label="Looking for a download", state=None, percent=None):
    return Row("T", "movie", label, state, percent, None, None, None, 1)


def test_finished_download_is_almost_ready_until_jellyfin_has_it():
    seen = {}
    settle(row("Downloading", "downloading", 96), None, seen, NOW)
    later = NOW + timedelta(minutes=5)
    assert settle(row(), None, seen, later).label == "Almost ready"
    assert settle(row("Ready to watch"), None, seen, later).label == "Ready to watch"
    assert settle(row(), None, seen, NOW + timedelta(hours=1)).label == "Looking for a download"


def test_removed_download_is_not_almost_ready():
    seen = {}
    settle(row("Downloading", "downloading", 96), None, seen, NOW)
    settle(row("Downloading", "downloading", 40), None, seen, NOW)  # a new try
    assert settle(row(), None, seen, NOW).label == "Looking for a download"


def test_new_request_does_not_sound_stuck():
    asked = "2026-12-23T12:59:00.000Z"
    assert settle(row(), asked, {}, NOW).label == "Requested"
    assert settle(row(), asked, {}, NOW + timedelta(minutes=5)).label == "Looking for a download"
    assert settle(row(), "nonsense", {}, NOW).label == "Looking for a download"


def test_requests_that_move_are_refreshed_faster(signed_in):  # noqa: F811
    client, _ = signed_in
    body = client.get("/requests").text
    assert body.count("data-moving") == 1  # the download, not the one waiting for approval
