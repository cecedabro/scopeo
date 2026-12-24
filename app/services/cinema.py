"""The films of De Uitkijk, a cinema in Amsterdam: reading them from its homepage and finding out which
film each one is. Pure functions; what the website says is never trusted to be well-formed."""

import re
import unicodedata
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import NamedTuple

from app.clients.types import SearchResult

MAX_FILMS = 150
FILM_LINK = re.compile(r"/film/([a-z0-9-]{1,200})")
YEAR = re.compile(r"\b(?:19|20)\d\d\b")


class Film(NamedTuple):
    slug: str
    title: str
    year: int | None


class _Posters(HTMLParser):
    """A film is a link to /film/<slug> around a poster whose alt text is "Persona (1966)"."""

    def __init__(self):
        super().__init__()
        self.slug: str | None = None
        self.found: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        if tag == "a":
            link = FILM_LINK.fullmatch(given.get("href") or "")
            self.slug = link[1] if link else None
        elif tag == "img" and self.slug and (given.get("alt") or "").strip():
            self.found.setdefault(self.slug, given["alt"])

    def handle_endtag(self, tag):
        if tag == "a":
            self.slug = None


def _year(text: str) -> int | None:
    years = YEAR.findall(text)
    return int(years[-1]) if years else None


def _clean(title: str) -> str:
    """Without what the cinema adds: "| Tapis Rouge Classiques", "(4K Restoration)", "(1966)"."""
    plain = re.sub(r"\([^)]*\)", " ", title.split(" | ")[0])
    return " ".join(plain.split())[:200]


def parse_films(page: str) -> list[Film]:
    """The films on the homepage, in its order."""
    posters = _Posters()
    posters.feed(page)
    films = []
    for slug, title in posters.found.items():
        in_brackets = " ".join(re.findall(r"\([^)]*\)", title))
        if name := _clean(title):
            films.append(Film(slug, name, _year(in_brackets)))
    return films[:MAX_FILMS]


def parse_year(page: str) -> int | None:
    """The year on a film's own page ("Jaar: 1969"), for titles without one."""
    text = " ".join(re.sub(r"<[^>]*>", " ", page).split())
    found = re.search(r"\bJaar: ?((?:19|20)\d\d)\b", text)
    return int(found[1]) if found else None


def queries(title: str, year: int) -> list[str]:
    """What to search for, in this order. "year:1968" makes Seerr look at that year only. After a colon comes the
    film in "Cinema Mythologica: Ex Machina"; the part before a comma finds very long titles."""
    tries = [title, f"{title} year:{year}", title.rpartition(": ")[2], title.split(",")[0]]
    return list(dict.fromkeys(q for q in tries if len(q) >= 2))


def _names(title: str) -> list[str]:
    """What the film may be called: the whole title, or the part after a colon."""
    return list(dict.fromkeys([title, title.rpartition(": ")[2]]))


def _plain(text: str) -> str:
    letters = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.sub(r"[^\w\s]|_", " ", re.sub(r"[\u0300-\u036f]", "", letters)).split())


def _alike(a: str, b: str) -> float:
    a, b = _plain(a), _plain(b)
    if not a or not b:
        return 0
    if a == b:
        return 1
    if len(min(a, b, key=len)) >= 8 and (a in b or b in a):
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


def _years_apart(names: list[str], film: SearchResult) -> int:
    """How far the year may be off. A premiere and a release are often a year apart; a long title that is
    exactly the same is that film, whatever year the cinema gives."""
    same = any(_plain(n) == _plain(film.title) and len(_plain(n).split()) >= 4 for n in names)
    return 6 if same else 1


def best(found: list[SearchResult], originals: dict[int, str], title: str, year: int):
    """The film among search results, or None when it is not sure: a wrong film is worse than none.
    `originals` has the original titles, because the cinema may use those."""
    names = _names(title)
    sure = []
    for place, film in enumerate(found):
        if film.media_type != "movie" or not film.year:
            continue
        apart = abs(int(film.year) - year)
        called = (film.title, originals.get(film.tmdb_id, ""))
        alike = max(_alike(n, c) for n in names for c in called)
        if alike >= 0.8 and apart <= _years_apart(names, film):
            sure.append((-alike, apart, place, film))
    return min(sure, key=lambda s: s[:3])[3] if sure else None
