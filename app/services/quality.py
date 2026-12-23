"""The picture qualities someone can choose for a request.

These are quality profiles in Radarr and Sonarr with a fixed name: "1080p or lower" takes 1080p, and
something lower when that does not exist. Seerr's default profile must be one of them. Without such
profiles there is nothing to choose, and every request uses Seerr's default."""

import re
import time
from typing import NamedTuple

from app.clients.seerr import SeerrClient, SeerrError

PROFILE = re.compile(r"(2160|1080|720|480)p or lower")
KEEP = 600  # seconds; profiles hardly ever change
KEEP_NOTHING = 60  # when Seerr could not say


class Quality(NamedTuple):
    profile_id: int
    name: str
    standard: bool


_KNOWN: dict[str, tuple[float, list[Quality]]] = {}


def choices(raw: dict) -> list[Quality]:
    """Best first. Empty when there is no choice, or when it is not clear what the standard is."""
    standard = (raw.get("server") or {}).get("activeProfileId")
    found = []
    for p in raw.get("profiles") or []:
        match = PROFILE.fullmatch(p.get("name") or "")
        if match:
            found.append((int(match[1]), p["id"]))
    found.sort(reverse=True)
    if len(found) < 2 or standard not in [i for _, i in found]:
        return []
    return [Quality(i, "4K" if h == 2160 else f"{h}p", i == standard) for h, i in found]


def available(seerr: SeerrClient, cookie: str, media_type: str) -> list[Quality]:
    now = time.monotonic()
    if media_type in _KNOWN and _KNOWN[media_type][0] > now:
        return _KNOWN[media_type][1]
    try:
        found = choices(seerr.profiles(cookie, media_type))
    except SeerrError:
        found = []
    _KNOWN[media_type] = (now + (KEEP if found else KEEP_NOTHING), found)
    return found
