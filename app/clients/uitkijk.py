"""Reads the website of De Uitkijk. Only the daily job does this (cli.py cinema-refresh), never a page: the
app itself has no internet access. Their robots.txt allows the site with 5 seconds between pages, and
keeps robots away from api.uitkijk.nl, so that is not used."""

import httpx

SITE = "https://uitkijk.nl"
PAUSE = 5.0
MAX_BYTES = 3_000_000


class CinemaError(Exception):
    """The website could not be read."""


def read(path: str, transport: httpx.BaseTransport | None = None) -> str:
    headers = {"User-Agent": "film-list-reader/1.0"}
    try:
        with (
            httpx.Client(base_url=SITE, timeout=20.0, headers=headers, transport=transport) as c,
            c.stream("GET", path) as r,
        ):
            if r.status_code != 200:
                raise CinemaError(f"{path} answered {r.status_code}")
            body = b""
            for piece in r.iter_bytes():
                body += piece
                if len(body) > MAX_BYTES:
                    raise CinemaError(f"{path} is too large")
    except httpx.HTTPError as exc:
        raise CinemaError(f"{path} could not be read: {type(exc).__name__}") from exc
    return body.decode("utf-8", "replace")
