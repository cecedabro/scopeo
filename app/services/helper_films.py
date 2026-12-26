"""Films and series for the film helper: short plain rows, looked up in Seerr as the person who asks."""

import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError
from app.services import filters

ROWS, SIMILAR = 12, 8
OVERVIEW = 200
NEW_DAYS = 240  # long enough to be watchable at home
# English name -> TMDB's genre for films, and for series. None: no such genre there.
GENRES = {
    "action": (28, 10759),
    "adventure": (12, 10759),
    "animation": (16, 16),
    "comedy": (35, 35),
    "crime": (80, 80),
    "documentary": (99, 99),
    "drama": (18, 18),
    "family": (10751, 10751),
    "fantasy": (14, 10765),
    "history": (36, None),
    "horror": (27, None),
    "music": (10402, None),
    "mystery": (9648, 9648),
    "romance": (10749, None),
    "science fiction": (878, 10765),
    "thriller": (53, None),
    "war": (10752, 10768),
    "western": (37, 37),
}
OTHER_NAMES = {
    "sci-fi": "science fiction",
    "scifi": "science fiction",
    "romantic": "romance",
    "kids": "family",
    "children": "family",
    "funny": "comedy",
    "scary": "horror",
    "historical": "history",
    "animated": "animation",
    "musical": "music",
}
NAMES = {i: name for name, ids in GENRES.items() for i in ids if i} | {
    10759: "action and adventure",
    10765: "science fiction and fantasy",
    10768: "war and politics",
}
# English name -> the code of the language a title was made in.
LANGUAGES = {
    "arabic": "ar",
    "cantonese": "cn",
    "chinese": "zh",
    "czech": "cs",
    "danish": "da",
    "dutch": "nl",
    "english": "en",
    "finnish": "fi",
    "french": "fr",
    "german": "de",
    "greek": "el",
    "hebrew": "he",
    "hindi": "hi",
    "hungarian": "hu",
    "icelandic": "is",
    "italian": "it",
    "japanese": "ja",
    "korean": "ko",
    "norwegian": "no",
    "persian": "fa",
    "polish": "pl",
    "portuguese": "pt",
    "russian": "ru",
    "spanish": "es",
    "swedish": "sv",
    "thai": "th",
    "turkish": "tr",
}
# What does not change about a title; the same for everyone.
_FACTS: dict[tuple[str, int], dict] = {}


@dataclass(frozen=True)
class Wish:
    """What someone is looking for. Everything is optional."""

    words: str = ""
    genre: str = ""
    language: str = ""  # a code, such as "fr"
    from_year: int = 0
    to_year: int = 0
    only: str = ""  # "movie" or "tv"

    def fits(self, row: dict) -> bool:
        """For lists that Seerr cannot filter."""
        year = row["year"] or 0
        return (
            (not self.only or row["media_type"] == self.only)
            and (not self.language or row["language"] == self.language)
            and (not self.from_year or year >= self.from_year)
            and (not self.to_year or 0 < year <= self.to_year)
        )


def state(status: str, downloading: bool) -> str:
    """SearchResult.status in the words of the helper."""
    if status in ("available", "partial"):
        return "here"
    if status in ("pending", "processing"):
        return "downloading" if downloading else "requested"
    return "none"


def genre_ids(word: str) -> tuple[int | None, int | None] | None:
    word = " ".join(word.lower().split())
    return GENRES.get(OTHER_NAMES.get(word, word))


def _row(kind: str, tmdb: int, status: str, downloading, facts: dict) -> dict:
    return {
        "media_type": kind,
        "tmdb_id": tmdb,
        **facts,
        "state": state(status, downloading(kind, tmdb)),
    }


def from_list(raw: dict, downloading, only: str | None = None) -> list[dict]:
    """Rows from any list of Seerr (search, discover, recommendations)."""
    items = {(i.get("mediaType"), i.get("id")): i for i in raw.get("results", [])}
    rows = []
    for r in filters.without_noise(seerr_parse.parse_search(raw)):
        if only and r.media_type != only:
            continue
        item = items[(r.media_type, r.tmdb_id)]
        vote = item.get("voteAverage") or 0
        facts = {
            "title": r.title,
            "year": int(r.year) if r.year else None,
            "genres": ", ".join(NAMES[g] for g in r.genre_ids if g in NAMES),
            "score": f"{vote:.1f}" if vote else "",
            "runtime": None,
            "language": item.get("originalLanguage") or "",
            "overview": r.overview[:OVERVIEW],
        }
        rows.append(_row(r.media_type, r.tmdb_id, r.status, downloading, facts))
    return rows


def title(
    seerr: SeerrClient, cookie: str, kind: str, tmdb: int, status, downloading
) -> dict | None:
    """The row of one title. `status` None: ask Seerr for that too."""
    key = (kind, tmdb)
    if key not in _FACTS or status is None:
        try:
            raw = seerr.media_details(cookie, tmdb, kind)
        except SeerrError:
            return None
        d = seerr_parse.parse_details(raw, tmdb, kind)
        if d is None:
            return None
        status = status or d.status
        ids = [g.get("id") for g in raw.get("genres") or []]
        _FACTS[key] = {
            "title": d.title,
            "year": int(d.year) if d.year else None,
            "genres": ", ".join(NAMES[i] for i in ids if i in NAMES),
            "score": d.rating or "",
            "runtime": d.runtime,
            "language": raw.get("originalLanguage") or "",
            "overview": d.overview[:OVERVIEW],
        }
    return _row(kind, tmdb, status, downloading, _FACTS[key])


def titles(seerr: SeerrClient, cookie: str, wanted: list[tuple], downloading) -> list[dict]:
    """wanted: (kind, tmdb id, status or None), in the order of the answer."""
    with ThreadPoolExecutor(6) as pool:
        rows = pool.map(lambda w: title(seerr, cookie, *w, downloading), wanted)
        return [r for r in rows if r]


def _of_genre(rows: list[dict], word: str) -> list[dict]:
    ids = genre_ids(word)
    if not ids:
        return rows
    names = {NAMES[i] for i in ids if i} | {OTHER_NAMES.get(word.lower(), word.lower())}
    return [r for r in rows if any(n in r["genres"] for n in names)]


def _mixed(films: list[dict], series: list[dict]) -> list[dict]:
    """Mostly films, with a few series."""
    few = series[: ROWS // 3]
    return films[: ROWS - len(few)] + few


def _discover(seerr: SeerrClient, cookie: str, kind: str, wish: Wish, downloading, today: date):
    """Seerr's own lists, filtered there: new, popular (liked now) or best (the highest scores)."""
    ids = genre_ids(wish.genre) or (None, None)
    old = bool(wish.from_year or wish.to_year)
    votes = 100 if wish.language or old else 200
    film, show = {"voteCountGte": votes}, {"voteCountGte": votes // 2}
    first = f"{wish.from_year}-01-01" if wish.from_year else ""
    last = f"{wish.to_year}-12-31" if wish.to_year else ""
    if kind == "new" and not old:
        first, last = (today - timedelta(days=NEW_DAYS)).isoformat(), today.isoformat()
        film["voteCountGte"], show["voteCountGte"] = (5, 5) if wish.language else (40, 20)
    for params, date_name, genre in (
        (film, "primaryReleaseDate", ids[0]),
        (show, "firstAirDate", ids[1]),
    ):
        more = {f"{date_name}Gte": first, f"{date_name}Lte": last}
        more |= {"language": wish.language, "genre": genre}
        more |= {"sortBy": "vote_average.desc" if kind == "best" else ""}
        params |= {k: v for k, v in more.items() if v}
    if wish.only == "tv":
        return from_list(seerr.discover(cookie, "tv", **show), downloading, "tv")
    films = from_list(seerr.discover(cookie, "movies", **film), downloading)
    if wish.only == "movie" or (ids[0] and not ids[1]):
        return films
    return _mixed(films, from_list(seerr.discover(cookie, "tv", **show), downloading))


def find(
    seerr: SeerrClient,
    cookie: str,
    kind: str,
    wish: Wish,
    cinema: list[int],
    downloading,
    today: date,
) -> list[dict]:
    """kind: new, popular, best, cinema, search or library. cinema: the films of De Uitkijk, by TMDB id."""
    if kind == "search":
        found = from_list(seerr.search(cookie, wish.words), downloading)
        # a remembered year can be wrong: rather another one than nothing
        return ([r for r in found if wish.fits(r)] or found)[:ROWS]
    if kind not in ("cinema", "library"):
        return _discover(seerr, cookie, kind, wish, downloading, today)[:ROWS]
    media = seerr.all_media(cookie).get("results", [])
    known = {(m.get("mediaType"), m.get("tmdbId")): m.get("status") for m in media}
    states = {k: seerr_parse.STATUSES.get(s, "requestable") for k, s in known.items() if k[1]}
    if kind == "cinema":
        wanted = [("movie", i, states.get(("movie", i), "requestable")) for i in cinema]
    else:
        wanted = [(*k, s) for k, s in states.items() if s in ("available", "partial")]
    rows = _of_genre(titles(seerr, cookie, wanted, downloading), wish.genre)
    rows = [r for r in rows if wish.fits(r)]
    if wish.words:
        rows = [r for r in rows if wish.words.lower() in r["title"].lower()] or rows
    if kind == "library":
        random.shuffle(rows)  # else the same twelve every evening
    return rows[:ROWS]


def similar(seerr: SeerrClient, cookie: str, kind: str, tmdb: int, downloading) -> list[dict]:
    return from_list(seerr.recommendations(cookie, tmdb, kind), downloading)[:SIMILAR]
