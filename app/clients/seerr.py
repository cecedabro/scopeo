"""The HTTP side of the Seerr client (human-owned). Scopeo only ever talks to Seerr as the logged-in
user, with that user's own Seerr session cookie; SeerrAdmin is the one exception. The pure parsing of what
Seerr answers lives in seerr_parse.py."""

from urllib.parse import quote

import httpx

# Building this takes 30 to 70 ms, and every httpx.Client makes its own unless it is given one. The clients
# themselves are not shared: they remember cookies, and those belong to one visitor.
TLS = httpx.create_ssl_context()


class SeerrError(Exception):
    """Seerr could not be reached or answered something unexpected."""


class SeerrAuthFailed(SeerrError):
    """Wrong username or password."""


class SeerrForbidden(SeerrError):
    """Seerr refuses this action for this user (no permission, or the request quota is used up)."""


class SeerrMissing(SeerrError):
    """Seerr does not know this."""


class SeerrSessionExpired(SeerrError):
    """The stored Seerr session is no longer accepted: the user must log in again."""


class SeerrClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self._base = base_url.rstrip("/")
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base,
            timeout=10.0,
            transport=self._transport,
            follow_redirects=False,
            verify=TLS,
        )

    def login(self, username: str, password: str) -> tuple[dict, str]:
        """Log in through Seerr (which checks the Jellyfin account). Returns (user json, cookie)."""
        try:
            with self._client() as c:
                r = c.post(
                    "/api/v1/auth/jellyfin", json={"username": username, "password": password}
                )
        except httpx.HTTPError as exc:
            raise SeerrError("Seerr is not reachable") from exc
        if r.status_code in (401, 403):
            raise SeerrAuthFailed
        if r.status_code != 200:
            raise SeerrError(f"Seerr answered {r.status_code}")
        sid = r.cookies.get("connect.sid")
        if not sid:
            raise SeerrError("Seerr sent no session")
        return r.json(), f"connect.sid={sid}"

    def _auth(self, cookie: str) -> dict[str, str]:
        return {"Cookie": cookie}

    def request(self, method: str, path: str, cookie: str, **kw) -> dict | list:
        try:
            with self._client() as c:
                r = c.request(method, path, headers=self._auth(cookie), **kw)
        except httpx.HTTPError as exc:
            raise SeerrError("Seerr is not reachable") from exc
        if r.status_code == 401:
            raise SeerrSessionExpired
        if r.status_code == 403:
            raise SeerrForbidden("Seerr refused")
        if r.status_code == 404:
            raise SeerrMissing("Seerr answered 404")
        if r.status_code >= 400:
            raise SeerrError(f"Seerr answered {r.status_code}")
        return r.json() if r.content else {}

    def get(self, path: str, cookie: str, **kw):
        return self.request("GET", path, cookie, **kw)

    def post(self, path: str, cookie: str, **kw):
        return self.request("POST", path, cookie, **kw)

    def search(self, cookie: str, query: str, page: int = 1) -> dict:
        # Seerr rejects "+" for a space (and other reserved characters) with a 400, so encode them all here.
        return self.get(f"/api/v1/search?query={quote(query, safe='')}&page={page}", cookie)

    def profiles(self, cookie: str, media_type: str) -> dict:
        """The default Radarr or Sonarr in Seerr, with its quality profiles."""
        base = "/api/v1/service/" + ("radarr" if media_type == "movie" else "sonarr")
        for server in self.get(base, cookie):
            if server.get("isDefault") and not server.get("is4k"):
                return self.get(f"{base}/{server['id']}", cookie)
        return {}

    def my_requests(self, cookie: str, seerr_user_id: int | None) -> dict:
        params = {"take": 30, "sort": "added"}
        if seerr_user_id is not None:
            params["requestedBy"] = seerr_user_id
        return self.get("/api/v1/request", cookie, params=params)

    def media_details(
        self, cookie: str, tmdb_id: int, media_type: str, language: str | None = None
    ) -> dict:
        kind = "movie" if media_type == "movie" else "tv"
        params = {"language": language} if language else None
        return self.get(f"/api/v1/{kind}/{tmdb_id}", cookie, params=params)

    def discover(self, cookie: str, section: str, **params) -> dict:
        """section: "trending", "movies" or "tv"; params such as genre, page and voteCountGte."""
        return self.get(f"/api/v1/discover/{section}", cookie, params=params or None)

    def recommendations(self, cookie: str, tmdb_id: int, media_type: str) -> dict:
        kind = "movie" if media_type == "movie" else "tv"
        return self.get(f"/api/v1/{kind}/{tmdb_id}/recommendations", cookie)

    def all_media(self, cookie: str) -> dict:
        """Everything that was ever requested or is in Jellyfin: ids and status only."""
        return self.get("/api/v1/media", cookie, params={"take": 5000, "filter": "all"})

    def newest_available(self, cookie: str, take: int) -> dict:
        """What was added to Jellyfin last. Only ids: titles need media_details."""
        params = {"take": take, "filter": "allavailable", "sort": "mediaAdded"}
        return self.get("/api/v1/media", cookie, params=params)


class SeerrAdmin(SeerrClient):
    """Seerr with its API key, which may do everything. Only for web/routes/manage.py, after checking
    who is asking. The `cookie` arguments are ignored."""

    def __init__(self, base_url: str, key: str, transport: httpx.BaseTransport | None = None):
        super().__init__(base_url, transport)
        self._key = key

    def _auth(self, cookie: str) -> dict[str, str]:
        return {"X-Api-Key": self._key}
