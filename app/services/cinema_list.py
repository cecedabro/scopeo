"""The stored list of De Uitkijk's films: filled by the daily job, matched to TMDB when someone looks."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import seerr_parse
from app.clients.seerr import SeerrClient, SeerrError, SeerrSessionExpired
from app.models import CinemaFilm
from app.services import cinema

FEWEST = 5  # fewer films than this: their page changed, and the old list is better
MAX_PAGES = 10  # film pages read in one run
AGAIN = timedelta(days=3)  # when to look once more for a film that was not found


class ListError(Exception):
    """The page did not look like a list of films."""


def refresh(db: Session, read: Callable[[str], str], pause: float) -> list[CinemaFilm]:
    """Make the stored list the same as the homepage. A film without a year gets it from its own page,
    which is read once."""
    films = cinema.parse_films(read("/"))
    if len(films) < FEWEST:
        raise ListError(f"only {len(films)} films found, the list stays as it was")
    old = {f.slug: f for f in db.scalars(select(CinemaFilm))}
    pages = 0
    for place, film in enumerate(films):
        row = old.pop(film.slug, None)
        if row is None:
            row = CinemaFilm(slug=film.slug, title=film.title, year=film.year)
            db.add(row)
        elif film.title != row.title or (film.year and film.year != row.year):
            row.title, row.year = film.title, film.year or row.year
            row.tmdb_id = row.looked_at = None
        row.position = place
        if row.year is None and pages < MAX_PAGES:
            time.sleep(pause)
            pages += 1
            row.year = cinema.parse_year(read(f"/film/{film.slug}"))
    for gone in old.values():
        db.delete(gone)
    db.commit()
    return stored(db)


def stored(db: Session) -> list[CinemaFilm]:
    return list(db.scalars(select(CinemaFilm).order_by(CinemaFilm.position)))


def _look_up(seerr: SeerrClient, cookie: str, title: str, year: int):
    for query in cinema.queries(title, year):
        raw = seerr.search(cookie, query)
        originals = {r["id"]: r.get("originalTitle") or "" for r in raw.get("results", [])}
        if found := cinema.best(seerr_parse.parse_search(raw), originals, title, year):
            return found
    return None


def match(db: Session, seerr: SeerrClient, cookie: str) -> None:
    """Find out which film each new title is. This takes a second or two once, and nothing after that."""
    now = datetime.now(UTC)
    todo = [
        f
        for f in stored(db)
        if f.year and not f.tmdb_id and (f.looked_at is None or now - f.looked_at > AGAIN)
    ]
    if not todo:
        return

    def one(film: CinemaFilm):
        try:
            return True, _look_up(seerr, cookie, film.title, film.year)
        except SeerrSessionExpired:
            raise
        except SeerrError:
            return False, None  # not looked at: the next visit tries again

    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(one, todo))
    for film, (looked, found) in zip(todo, answers, strict=True):
        if looked:
            film.looked_at = now
        if found:
            film.tmdb_id, film.film_title = found.tmdb_id, found.title
            film.film_year, film.poster_url = found.year, found.poster_url
    db.commit()
