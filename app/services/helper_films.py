"""Films and series for the film helper: short plain rows, looked up in Seerr as the person who asks."""

import random
from concurrent.futures import ThreadPoolExecutor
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
# What does not change about a title; the same for everyone.
_FACTS: dict[tuple[str, int], dict] = {}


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
        vote = items[(r.media_type, r.tmdb_id)].get("voteAverage") or 0
        facts = {
            "title": r.title,
            "year": int(r.year) if r.year else None,
            "genres": ", ".join(NAMES[g] for g in r.genre_ids if g in NAMES),
            "score": f"{vote:.1f}" if vote else "",
            "runtime": None,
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


def find(
    seerr: SeerrClient,
    cookie: str,
    kind: str,
    words: str,
    genre: str,
    cinema: list[int],
    downloading,
    today: date,
) -> list[dict]:
    """kind: new, popular, cinema, search or library. cinema: the films of De Uitkijk, by TMDB id."""
    if kind == "search":
        return from_list(seerr.search(cookie, words), downloading)[:ROWS]
    if kind in ("cinema", "library"):
        media = seerr.all_media(cookie).get("results", [])
        known = {(m.get("mediaType"), m.get("tmdbId")): m.get("status") for m in media}
        states = {k: seerr_parse.STATUSES.get(s, "requestable") for k, s in known.items() if k[1]}
        if kind == "cinema":
            wanted = [("movie", i, states.get(("movie", i), "requestable")) for i in cinema]
        else:
            wanted = [(*k, s) for k, s in states.items() if s in ("available", "partial")]
        rows = _of_genre(titles(seerr, cookie, wanted, downloading), genre)
        if words:
            rows = [r for r in rows if words.lower() in r["title"].lower()] or rows
        if kind == "library":
            random.shuffle(rows)  # else the same twelve every evening
        return rows[:ROWS]
    ids = genre_ids(genre) or (None, None)
    film, show = {"voteCountGte": 200}, {"voteCountGte": 200}
    if kind == "new":
        since = (today - timedelta(days=NEW_DAYS)).isoformat()
        film = {"voteCountGte": 40, "primaryReleaseDateGte": since}
        film["primaryReleaseDateLte"] = today.isoformat()
        show = {"voteCountGte": 20, "firstAirDateGte": since, "firstAirDateLte": today.isoformat()}
    if ids[0]:
        film["genre"] = ids[0]
    if ids[1]:
        show["genre"] = ids[1]
    films = from_list(seerr.discover(cookie, "movies", **film), downloading)
    if ids[0] and not ids[1]:
        return films[:ROWS]
    return _mixed(films, from_list(seerr.discover(cookie, "tv", **show), downloading))


def similar(seerr: SeerrClient, cookie: str, kind: str, tmdb: int, downloading) -> list[dict]:
    return from_list(seerr.recommendations(cookie, tmdb, kind), downloading)[:SIMILAR]
