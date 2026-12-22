"""Pure parsing of what Seerr answers. No network, no database here (agent task file: A01-A03).
Seerr's JSON shapes are in SPEC.md section 3. The dataclasses are in app/clients/types.py (do not edit)."""

from app.clients.types import Details, MyRequest, SearchResult

POSTER = "https://image.tmdb.org/t/p/w342"
BACKDROP = "https://image.tmdb.org/t/p/w1280"
STATUSES = {2: "pending", 3: "processing", 4: "partial", 5: "available"}


def parse_search(raw: dict) -> list[SearchResult]:
    """Turn Seerr's `/api/v1/search` answer into SearchResult objects."""
    STATUS_MAP = {2: "pending", 3: "processing", 4: "partial", 5: "available"}
    results: list[SearchResult] = []
    for item in raw.get("results", []):
        media_type = item.get("mediaType")
        if media_type not in ("movie", "tv"):
            continue
        title = item.get("title") or item.get("name")
        if not title:
            continue
        date_key = "releaseDate" if media_type == "movie" else "firstAirDate"
        date_str = item.get(date_key) or ""
        year = date_str[:4] if len(date_str) >= 4 and date_str[:4].isdigit() else None
        overview = item.get("overview") or ""
        if len(overview) > 300:
            overview = overview[:299].rstrip() + "…"
        poster = item.get("posterPath")
        poster_url = POSTER + poster if poster else None
        media_info = item.get("mediaInfo") or {}
        status_code = media_info.get("status")
        status = (
            STATUS_MAP.get(status_code, "requestable") if status_code is not None else "requestable"
        )
        results.append(
            SearchResult(
                tmdb_id=item["id"],
                media_type=media_type,
                title=title,
                year=year,
                overview=overview,
                poster_url=poster_url,
                status=status,
            )
        )
    return results


def parse_request(raw: dict) -> MyRequest:
    """Turn one item of Seerr's `/api/v1/request` list into a MyRequest.

    1. request_id = raw["id"]; request_status = raw["status"]; media_type = raw["type"].
    2. tmdb_id = raw["media"]["tmdbId"]; media_status = raw["media"].get("status", 1).
    3. downloads = tuple of the entries in raw["media"].get("downloadStatus"), which may be missing or
       None (then an empty tuple). Keep the entries untouched.
    """
    media = raw["media"]
    download_status = media.get("downloadStatus")
    downloads = tuple(download_status) if download_status else ()
    return MyRequest(
        request_id=raw["id"],
        tmdb_id=media["tmdbId"],
        media_type=raw["type"],
        request_status=raw["status"],
        media_status=media.get("status", 1),
        downloads=downloads,
    )


def request_body(tmdb_id: int, media_type: str) -> dict:
    """The JSON body for Seerr's `POST /api/v1/request`.

    1. "movie" -> {"mediaType": "movie", "mediaId": tmdb_id}
    2. "tv" -> {"mediaType": "tv", "mediaId": tmdb_id, "seasons": "all"}
    3. anything else -> raise ValueError.
    """
    if media_type == "movie":
        return {"mediaType": "movie", "mediaId": tmdb_id}
    elif media_type == "tv":
        return {"mediaType": "tv", "mediaId": tmdb_id, "seasons": "all"}
    else:
        raise ValueError(f"Unsupported media type: {media_type}")


def parse_title(raw: dict, media_type: str) -> str | None:
    """The title from Seerr's `/api/v1/movie/{id}` or `/api/v1/tv/{id}` answer.

    1. For media_type "movie" read raw["title"]; for anything else read raw["name"] (use .get).
    2. Not a str -> None. Strip spaces; empty after stripping -> None. Otherwise the stripped text.
    """
    key = "title" if media_type == "movie" else "name"
    val = raw.get(key)
    if not isinstance(val, str):
        return None
    stripped = val.strip()
    return stripped if stripped else None


def image_url(base: str, path: object) -> str | None:
    """A TMDB image address, only for a plain "/name.ext" path."""
    if isinstance(path, str) and path.startswith("/") and path.count("/") == 1:
        return base + path
    return None


def parse_details(raw: dict, tmdb_id: int, media_type: str) -> Details | None:
    """The title page, from Seerr's `/api/v1/movie/{id}` or `/api/v1/tv/{id}`."""
    title = parse_title(raw, media_type)
    if title is None:
        return None
    date = raw.get("releaseDate" if media_type == "movie" else "firstAirDate") or ""
    vote = raw.get("voteAverage")
    runtime = raw.get("runtime") if media_type == "movie" else None
    return Details(
        tmdb_id=tmdb_id,
        media_type=media_type,
        title=title,
        year=date[:4] if date[:4].isdigit() else None,
        overview=raw.get("overview") or "",
        tagline=raw.get("tagline") or "",
        poster_url=image_url(POSTER, raw.get("posterPath")),
        backdrop_url=image_url(BACKDROP, raw.get("backdropPath")),
        genres=tuple(g["name"] for g in raw.get("genres") or [] if g.get("name"))[:4],
        runtime=runtime if isinstance(runtime, int) and runtime > 0 else None,
        rating=f"{vote:.1f}" if isinstance(vote, int | float) and vote > 0 else None,
        status=STATUSES.get((raw.get("mediaInfo") or {}).get("status"), "requestable"),
    )
