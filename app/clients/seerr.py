"""The HTTP side of the Seerr client (human-owned). Scopeo only ever talks to Seerr as the logged-in
user, with that user's own Seerr session cookie. No admin key is involved. The pure parsing of what
Seerr answers lives in seerr_parse.py."""

import httpx


class SeerrError(Exception):
    """Seerr could not be reached or answered something unexpected."""


class SeerrAuthFailed(SeerrError):
    """Wrong username or password."""


class SeerrSessionExpired(SeerrError):
    """The stored Seerr session is no longer accepted: the user must log in again."""


class SeerrClient:
    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self._base = base_url.rstrip("/")
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base, timeout=10.0, transport=self._transport, follow_redirects=False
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

    def request(self, method: str, path: str, cookie: str, **kw) -> dict | list:
        try:
            with self._client() as c:
                r = c.request(method, path, headers={"Cookie": cookie}, **kw)
        except httpx.HTTPError as exc:
            raise SeerrError("Seerr is not reachable") from exc
        if r.status_code in (401, 403):
            raise SeerrSessionExpired
        if r.status_code >= 400:
            raise SeerrError(f"Seerr answered {r.status_code}")
        return r.json() if r.content else {}

    def get(self, path: str, cookie: str, **kw):
        return self.request("GET", path, cookie, **kw)

    def post(self, path: str, cookie: str, **kw):
        return self.request("POST", path, cookie, **kw)
