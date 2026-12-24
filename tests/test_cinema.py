"""The list of De Uitkijk's films: reading, recognising, storing and requesting (human-owned)."""

import httpx
import pytest
from sqlalchemy import select

from app.clients import uitkijk
from app.clients.types import SearchResult
from app.models import CinemaFilm
from app.services import cinema, cinema_list, present
from tests.test_pages import signed_in  # noqa: F401  (fixture)


def poster(slug, alt):
    return (
        f'<li><a class="x" href="/film/{slug}"><img alt="{alt}" src="a"><span>{alt}</span></a></li>'
    )


PAGE = "<h1>Films</h1><a href='/info'><img alt='Logo'></a>" + "".join(
    [
        poster("dune-2021", "Dune (2021)"),
        poster("maud", "My Night at Maud’s | Tapis Rouge Classiques x De Uitkijk"),
        poster("pont-neuf", "Les Amants Du  Pont-Neuf (4K Restoration) (1991)"),
        poster("dune-2021", "Dune (2021)"),
        poster("ex-machina", "Cinema Mythologica: Ex Machina (2014)"),
        poster("salo", "Sal&ograve;, or the 120 Days of Sodom (1975)"),
        '<a href="/film/../../evil"><img alt="Evil (2001)"></a>',
        '<a href="https://evil.example/film/x"><img alt="Evil (2001)"></a>',
        '<a href="/film/no-title"><img alt=""></a><a href="/film/broken',
    ]
)


def test_films_on_the_homepage():
    assert cinema.parse_films(PAGE) == [
        ("dune-2021", "Dune", 2021),
        ("maud", "My Night at Maud’s", None),
        ("pont-neuf", "Les Amants Du Pont-Neuf", 1991),
        ("ex-machina", "Cinema Mythologica: Ex Machina", 2014),
        ("salo", "Salò, or the 120 Days of Sodom", 1975),
    ]
    assert cinema.parse_films("") == []


def test_year_on_the_films_own_page():
    assert cinema.parse_year("<b>Jaar:</b> <span>1969</span><b>Land:</b>") == 1969
    assert cinema.parse_year("In 1969 begon het") is None


def film(i, title, year, kind="movie"):
    return SearchResult(i, kind, title, year, "", None, "requestable")


@pytest.mark.parametrize(
    "title,year,found,originals,expected",
    [
        ("Control", 2007, [film(1, "Control", "2023"), film(2, "Control", "2007")], {}, 2),
        ("Ex Machina", 2014, [film(3, "Ex Machina", "2015")], {}, 3),
        ("Cinema Mythologica: Ex Machina", 2014, [film(3, "Ex Machina", "2015")], {}, 3),
        (
            "Les Amants Du Pont-Neuf",
            1991,
            [film(4, "The Lovers on the Bridge", "1991")],
            {4: "Les Amants du Pont-Neuf"},
            4,
        ),
        ("Salò, or the 120 Days", 1975, [film(5, "Salo or the 120 days", "1976")], {}, 5),
        # A long title that is the same: the cinema has another year. A short one: another film.
        ("Notes Towards an African Orestes", 1970, [film(6, "Notes Towards an African Orestes", "1975")], {}, 6),
        ("The Girls", 1968, [film(7, "The Girls", "1972")], {}, None),
        ("The Girls", 1968, [film(8, "The Psychedelic Girls", "1968")], {}, None),
        ("Persona", 1966, [film(9, "Persona", "1966", "tv")], {}, None),
        ("Persona", 1966, [film(9, "Persona", None)], {}, None),
        ("Persona", 1966, [], {}, None),
    ],
)  # fmt: skip
def test_only_a_sure_match_counts(title, year, found, originals, expected):
    match = cinema.best(found, originals, title, year)
    assert (match.tmdb_id if match else None) == expected


def test_refresh_keeps_what_is_known_and_drops_what_is_gone(db):
    asked = []

    def read(path):
        asked.append(path)
        return PAGE if path == "/" else "Jaar: 1969"

    films = cinema_list.refresh(db, read, 0)
    assert [(f.slug, f.year) for f in films][:2] == [("dune-2021", 2021), ("maud", 1969)]
    assert asked == ["/", "/film/maud"]
    films[0].tmdb_id = 1
    db.commit()

    without_ex = PAGE.replace("/film/ex-machina", "/film/another").replace("Ex Machina", "Other")
    cinema_list.refresh(db, lambda p: asked.append(p) or without_ex, 0)
    assert asked[2:] == ["/"]  # the year of "maud" is known, its page is not read again
    slugs = {f.slug: f.tmdb_id for f in db.scalars(select(CinemaFilm))}
    assert "ex-machina" not in slugs and "another" in slugs and slugs["dune-2021"] == 1


def test_a_changed_website_does_not_empty_the_list(db):
    cinema_list.refresh(db, lambda p: PAGE if p == "/" else "", 0)
    with pytest.raises(cinema_list.ListError):
        cinema_list.refresh(db, lambda p: "<html>New design</html>", 0)
    assert len(cinema_list.stored(db)) == 5


def test_reader_gives_up_on_errors_and_huge_pages():
    def site(status, body=b""):
        return httpx.MockTransport(lambda q: httpx.Response(status, content=body))

    assert uitkijk.read("/", site(200, b"hello")) == "hello"
    for transport in (site(500), site(302), site(200, b"x" * (uitkijk.MAX_BYTES + 1))):
        with pytest.raises(uitkijk.CinemaError):
            uitkijk.read("/", transport)


def fill(db):
    db.add(CinemaFilm(slug="dune", title="Dune", year=2021, position=0))
    db.add(CinemaFilm(slug="odd", title="Odd & <b>Rare</b>", year=1999, position=1))
    db.commit()


def test_page_recognises_films_once_and_offers_a_search_for_the_rest(signed_in, db):  # noqa: F811
    client, state = signed_in
    fill(db)
    body = client.get("/uitkijk").text
    assert 'href="/title/movie/' in body and "Odd &amp; &lt;b&gt;Rare" in body
    assert "/search?q=Odd%20%26%20%3Cb%3ERare%3C/b%3E" in body
    searches = [c for c in state["calls"] if c[1] == "/api/v1/search"]
    client.get("/uitkijk")
    assert [c for c in state["calls"] if c[1] == "/api/v1/search"] == searches


def test_discover_shows_the_row_once_films_are_recognised(signed_in, db):  # noqa: F811
    client, _ = signed_in
    fill(db)
    assert "Now at De Uitkijk" not in client.get("/discover").text
    assert "Now at De Uitkijk" in client.get("/discover").text  # recognised after the first page


def test_request_from_the_list_comes_back_to_it(signed_in):  # noqa: F811
    client, _ = signed_in
    form = {"media_type": "movie", "tmdb_id": "1", "come_back": "uitkijk"}
    origin = {"Origin": "http://testserver"}
    r = client.post("/request", data=form, headers=origin, follow_redirects=False)
    assert r.headers["location"] == "/uitkijk#film-1"
    r = client.post(
        "/request", data=form | {"come_back": "//evil"}, headers=origin, follow_redirects=False
    )
    assert r.headers["location"] == "/requests?requested=1"


def test_phases():
    assert present.phase("Looking for a download") == present.phase("Requested") == "looking"
    assert present.phase("Requested", ("soon_cinema", None)) == "later"
    assert present.phase("Ready to watch", ("soon_cinema", None)) == "ready"
    assert present.phase("Something new") == "later"


def test_requests_carry_their_phase(signed_in):  # noqa: F811
    client, _ = signed_in
    body = client.get("/requests?requested=1").text
    assert 'data-phase="downloading"' in body and body.count("row-item new") == 1
    assert "row-item new" not in client.get("/requests").text
