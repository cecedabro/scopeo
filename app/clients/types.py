"""Plain data shapes shared by the Seerr parsing and the pages (human-owned, the agent never edits)."""

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class SearchResult:
    tmdb_id: int
    media_type: str  # "movie" or "tv"
    title: str
    year: str | None
    overview: str
    poster_url: str | None
    status: str  # "requestable", "pending", "processing", "partial" or "available"
    # Extra facts for the card; not part of what makes two results equal.
    dutch_title: str | None = field(default=None, compare=False)  # "Zwartboek" for "Black Book"
    genre_ids: tuple[int, ...] = field(default=(), compare=False)
    released: date | None = field(default=None, compare=False)


@dataclass(frozen=True)
class MyRequest:
    request_id: int
    tmdb_id: int
    media_type: str
    request_status: int  # Seerr: 1 waiting for approval, 2 approved, 3 declined
    media_status: int  # Seerr: 1 unknown, 2 pending, 3 processing, 4 partly available, 5 available
    downloads: tuple[dict, ...]  # Seerr's media.downloadStatus entries, untouched
    asked: str | None = field(default=None, compare=False)  # when, as Seerr writes it


@dataclass(frozen=True)
class Row:
    title: str
    media_type: str
    label: str
    state: (
        str | None
    )  # "downloading", "importing", "connecting", "waiting", "problem" or None (no download yet)
    percent: int | None
    eta: str | None
    size: str | None
    note: str | None = None  # set when a request has several downloads
    tmdb_id: int | None = None  # for the link to the title page
    request_id: int | None = field(default=None, compare=False)
    speed: str | None = None  # "3.4 MB/s"
    quiet: bool = False  # nobody has been sharing it for a while
    done: float | None = field(
        default=None, compare=False
    )  # percent for the bar, not rounded to whole


@dataclass(frozen=True)
class Details:
    tmdb_id: int
    media_type: str
    title: str
    year: str | None
    overview: str
    tagline: str
    poster_url: str | None
    backdrop_url: str | None
    genres: tuple[str, ...]
    runtime: int | None  # minutes (movies)
    rating: str | None  # "8.1"
    status: str  # as SearchResult.status
    dutch_title: str | None = None
    cast: tuple[str, ...] = ()
    trailer_url: str | None = None
    jellyfin_url: str | None = None
