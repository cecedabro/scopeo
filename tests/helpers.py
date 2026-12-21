import httpx

from app.clients.seerr import SeerrClient
from app.config import get_settings
from app.services import invites


def fake_seerr(users: dict[str, str], jellyfin_names: dict[str, str] | None = None) -> SeerrClient:
    """A Seerr that accepts the given {username: password} and answers like the real one."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/jellyfin":
            import json

            body = json.loads(request.content)
            if users.get(body["username"]) == body["password"]:
                name = (jellyfin_names or {}).get(body["username"], body["username"])
                return httpx.Response(
                    200,
                    json={"id": 7, "jellyfinUsername": name},
                    headers={"set-cookie": "connect.sid=s%3Aabc; Path=/; HttpOnly"},
                )
            return httpx.Response(401)
        return httpx.Response(404)

    return SeerrClient("http://seerr.test", transport=httpx.MockTransport(handler))


def make_invite(db, username="dad", admin=False, hours=None):
    invite, raw = invites.create(db, get_settings(), username, hours, admin)
    return invite, raw


def redeem_via_http(client, raw):
    return client.post("/_r", json={"t": raw})
