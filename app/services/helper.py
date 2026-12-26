"""The film helper: conversations of people with the assistant (a separate service with its own model).

That service never learns who asks. It gets a random conversation id, and while it answers it may look things
up with that id (app/internal.py). So the id is worth nothing outside a question that is being answered.
Conversations are in memory only: a restart forgets them."""

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.config import Settings

KEEP = 3600.0  # seconds after the last question
MOST = 200  # conversations at the same time
REMEMBER = 6  # messages that go along with a question
LENGTH = 1500  # characters of one message
LONGEST = 300.0  # seconds; an answer that takes longer was cut off somewhere
PER_HOUR = 40  # questions of one person
ADDS = 5  # titles that one question can add to the requests
COPY_KEEP = 600.0  # as long as the service itself keeps the id of a copy


class Busy(Exception):
    """This conversation is still waiting for an answer, or this person asked very much."""


@dataclass
class Conversation:
    device_id: int
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    messages: list[dict] = field(default_factory=list)
    titles: set[tuple[str, int]] = field(default_factory=set)  # what the service got from us
    copies: dict[str, tuple[str, int, float, str]] = field(default_factory=dict)
    added: dict[tuple[str, int], int] = field(default_factory=dict)  # by this question -> request
    shown: list[tuple[str, int]] = field(default_factory=list)  # posters under the last answer
    answering: bool = False
    stopped: bool = False  # the person pressed stop
    used_at: float = 0.0


class Conversations:
    def __init__(self, clock=time.monotonic):
        self._clock, self._lock = clock, threading.Lock()
        self._all: dict[str, Conversation] = {}
        self._asked: dict[int, list[float]] = {}  # user -> when

    def _busy(self, talk: Conversation) -> bool:
        return talk.answering and self._clock() - talk.used_at < LONGEST

    def begin(self, key: str, device_id: int, user_id: int, text: str) -> Conversation:
        """A question in conversation `key`, or in a new one when we do not know it (any more)."""
        now = self._clock()
        with self._lock:
            self._all = {k: c for k, c in self._all.items() if now - c.used_at < KEEP}
            asked = [t for t in self._asked.get(user_id, ()) if now - t < 3600]
            talk = self._all.get(key)
            if talk is None or talk.device_id != device_id:
                talk = Conversation(device_id)
            if self._busy(talk) or len(asked) >= PER_HOUR or len(self._all) >= MOST:
                raise Busy
            self._asked[user_id] = [*asked, now]
            self._all[talk.id] = talk
            talk.answering, talk.stopped, talk.used_at = True, False, now
            talk.added = {}
            talk.messages = [*talk.messages, {"role": "user", "text": text[:LENGTH]}][-REMEMBER:]
            return talk

    def end(self, talk: Conversation, answer: str) -> None:
        with self._lock:
            if answer.strip():
                talk.messages.append({"role": "assistant", "text": answer.strip()[:LENGTH]})
            else:
                talk.messages.pop()  # no answer came: the question does not count
            talk.answering, talk.used_at = False, self._clock()

    def of(self, key: str, device_id: int) -> Conversation | None:
        """The conversation with this id, when it belongs to this device."""
        talk = self._all.get(key)
        return talk if talk and talk.device_id == device_id else None

    def stop(self, key: str, device_id: int) -> None:
        """Ends the answer that is being written; web/routes/helper.py looks at this a few times a second."""
        if talk := self.of(key, device_id):
            talk.stopped = True

    def answering(self, key: str) -> Conversation | None:
        """The conversation with this id, only while its question is being answered."""
        talk = self._all.get(key)
        return talk if talk and self._busy(talk) else None

    def offer(self, talk: Conversation, copy_id: str, kind: str, tmdb_id: int, about: str) -> None:
        talk.copies[copy_id] = (kind, tmdb_id, self._clock(), about)

    def offered(self, device_id: int, copy_id: str, kind: str, tmdb_id: int) -> str | None:
        """What was said about this copy, when this device was offered it for this title a moment ago."""
        for talk in list(self._all.values()):
            copy = talk.copies.get(copy_id)
            if copy and talk.device_id == device_id and copy[:2] == (kind, tmdb_id):
                return copy[3] if self._clock() - copy[2] < COPY_KEEP else None
        return None


conversations = Conversations()


def ready(settings: Settings) -> bool:
    """Everything the helper needs is set. Without it nothing of it is on the site."""
    s = settings
    keys = (s.helper_ask_key, s.helper_switch_key, s.helper_lookup_key)
    return bool(s.helper_ask_url and s.helper_switch_url) and all(len(k) >= 32 for k in keys)


# --- what comes back from the service: only what we know, each of the right kind ---
_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_WORD = re.compile(r"[\w .+-]{1,20}")


def _number(value, most: float = 10**14) -> int | None:
    good = isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= most
    return int(value) if good else None


def _word(value) -> str:
    return value if isinstance(value, str) and _WORD.fullmatch(value) else ""


def title_of(event: dict) -> tuple[str, int] | None:
    kind, tmdb = event.get("media_type"), _number(event.get("tmdb_id"), 9_999_999)
    return (kind, tmdb) if kind in ("movie", "tv") and tmdb else None


def copy_of(item: dict) -> dict | None:
    """One other copy, or None when something about it is not right."""
    key = item.get("copy_id")
    size, sharers = _number(item.get("size")), _number(item.get("sharers"))
    if not isinstance(key, str) or not _ID.fullmatch(key) or not size or sharers is None:
        return None
    spoken = item.get("languages") if isinstance(item.get("languages"), list) else []
    return {
        "copy_id": key,
        "quality": _word(item.get("quality")),
        "size": size,
        "sharers": sharers,
        "languages": [w for w in map(_word, spoken[:3]) if w],
    }


def download_of(item: dict) -> dict:
    return {
        "percent": min(_number(item.get("percent")) or 0, 100),
        "speed": _number(item.get("speed")),
        "sharers": _number(item.get("sharers")),
        "listed": _number(item.get("sharers_listed")),
        "size": _number(item.get("size")),
        "seconds_left": _number(item.get("seconds_left")),
        "season": _number(item.get("season"), 1000),
    }


def source_of(item: dict) -> dict | None:
    """A page on the web that the answer names by its number. Only https, and shown with its real host."""
    number, url, title = _number(item.get("n"), 99), item.get("url"), item.get("title")
    if not number or not isinstance(url, str) or len(url) > 1000 or not isinstance(title, str):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.scheme != "https" or "." not in host or parts.username is not None:
        return None
    return {"n": number, "url": url, "title": title[:160] or host, "host": host}


def items_of(event: dict) -> list[dict]:
    items = event.get("items")
    return [i for i in items[:12] if isinstance(i, dict)] if isinstance(items, list) else []
