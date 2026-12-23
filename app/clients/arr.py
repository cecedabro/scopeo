"""Radarr and Sonarr, only for stopping downloads and removing titles. Their API keys give full control,
so nothing else in Scopeo may use this, and every caller first checks who is asking (web/routes/manage.py)."""

import httpx

from app.clients.seerr import TLS


class ArrError(Exception):
    """Radarr or Sonarr could not be reached or refused."""


class ArrClient:
    """kind: "movie" (Radarr) or "series" (Sonarr); the two APIs are the same apart from that word."""

    def __init__(
        self, base_url: str, key: str, kind: str, transport: httpx.BaseTransport | None = None
    ):
        self._base, self._key = base_url.rstrip("/"), key
        self.kind, self._transport = kind, transport

    def _call(self, method: str, path: str, **kw):
        try:
            with httpx.Client(
                base_url=self._base, timeout=20.0, transport=self._transport, verify=TLS
            ) as c:
                r = c.request(method, f"/api/v3{path}", headers={"X-Api-Key": self._key}, **kw)
        except httpx.HTTPError as exc:
            raise ArrError(f"{self.kind}: not reachable") from exc
        if r.status_code >= 400:
            raise ArrError(f"{self.kind}: {method} answered {r.status_code}")
        try:
            return r.json() if r.content else {}
        except ValueError as exc:
            raise ArrError(f"{self.kind}: unexpected answer") from exc

    def find(self, tmdb_id: int) -> dict | None:
        """The title as Radarr or Sonarr knows it, or None when it is not there."""
        items = self._call("GET", f"/{self.kind}")
        return next((i for i in items if i.get("tmdbId") == tmdb_id), None)

    def downloads(self, item_id: int) -> list[dict]:
        found = self._call("GET", "/queue/details", params={f"{self.kind}Id": item_id})
        # Checked again here: a filter that is ignored must never remove someone else's download.
        return [d for d in found if d.get(f"{self.kind}Id") == item_id]

    def stop(self, downloads: list[dict]) -> None:
        """Remove downloads, their torrents and what they had fetched so far."""
        if downloads:
            self._call(
                "DELETE",
                "/queue/bulk",
                params={"removeFromClient": "true", "blocklist": "false"},
                json={"ids": [d["id"] for d in downloads]},
            )

    def save(self, item: dict) -> None:
        self._call("PUT", f"/{self.kind}/{item['id']}", json=item)

    def remove(self, item_id: int, files: bool) -> None:
        params = {"deleteFiles": "true" if files else "false"}
        self._call("DELETE", f"/{self.kind}/{item_id}", params=params)
