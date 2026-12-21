"""Pure parsing of what Seerr answers. No network, no database here (agent task file: A01-A03).
Seerr's JSON shapes are in SPEC.md section 3. The dataclasses are in app/clients/types.py (do not edit)."""

from app.clients.types import MyRequest, SearchResult

POSTER = "https://image.tmdb.org/t/p/w185"


def parse_search(raw: dict) -> list[SearchResult]:
    """TODO (task A01). Turn Seerr's `/api/v1/search` answer into SearchResult objects.

    1. Loop over `raw.get("results", [])`; keep only items whose `mediaType` is "movie" or "tv"
       (skip "person" and anything else).
    2. title: `title` for a movie, `name` for tv; skip the item if there is no title.
    3. year: first 4 characters of `releaseDate` (movie) or `firstAirDate` (tv), if they are digits, else None.
    4. overview: `overview` or "" ; if longer than 300 characters keep the first 299, strip trailing
       spaces and add "…" (so the result is at most 300 characters).
    5. poster_url: POSTER + `posterPath` when there is one, else None.
    6. status from `mediaInfo.status` (the key `mediaInfo` may be missing): 2 -> "pending",
       3 -> "processing", 4 -> "partial", 5 -> "available", anything else or missing -> "requestable".
    7. tmdb_id is the item's `id`.
    """
    raise NotImplementedError


def parse_request(raw: dict) -> MyRequest:
    """TODO (task A02). Turn one item of Seerr's `/api/v1/request` list into a MyRequest.

    1. request_id = raw["id"]; request_status = raw["status"]; media_type = raw["type"].
    2. tmdb_id = raw["media"]["tmdbId"]; media_status = raw["media"].get("status", 1).
    3. downloads = tuple of the entries in raw["media"].get("downloadStatus"), which may be missing or
       None (then an empty tuple). Keep the entries untouched.
    """
    raise NotImplementedError


def request_body(tmdb_id: int, media_type: str) -> dict:
    """TODO (task A03). The JSON body for Seerr's `POST /api/v1/request`.

    1. "movie" -> {"mediaType": "movie", "mediaId": tmdb_id}
    2. "tv" -> {"mediaType": "tv", "mediaId": tmdb_id, "seasons": "all"}
    3. anything else -> raise ValueError.
    """
    raise NotImplementedError
