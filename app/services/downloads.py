"""What Radarr and Sonarr are downloading, read every few seconds: the state shown on a request, the speed,
and the history of each download (table download_events). One thread does the reading, started in main.py.

Seerr reports downloads too, but without the reason: a torrent that nobody is connected to yet looks the
same there as a broken one ("warning"). Without fresh data from here the pages still use Seerr's."""

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from app.clients.arr import ArrClient, ArrError
from app.models import DownloadEvent
from app.services.progress import human_size, percent

log = logging.getLogger("scopeo.downloads")

BUSY, IDLE = 2.0, 10.0  # seconds between two looks: while someone watches a request, and otherwise
WATCHED = 10.0  # this long after a page asked, someone is still watching
FRESH = 30.0  # older than this is not shown
MISSING = 20.0  # gone from the queue this long: finished or removed (Radarr's queue is empty after a restart)
# A state must last this long before it is shown and logged. Torrents often lose everyone for a moment.
HOLD_PROBLEM, HOLD_STALL = 60.0, 30.0
QUIET = timedelta(minutes=10)  # connecting for so long that it is fair to say nobody shares it
WINDOW = 30.0  # the speed is the average over this time
KEEP = timedelta(days=90)
ENDED = ("imported", "failed", "gone")


def raw_state(rec: dict) -> tuple[str, str]:
    """(state, reason) of one item of Radarr's or Sonarr's queue. States as in progress.download_state()."""
    status, tracked = rec.get("status") or "", rec.get("trackedDownloadState") or ""
    reason = rec.get("errorMessage") or next(
        (m for s in rec.get("statusMessages") or () for m in s.get("messages") or ()), ""
    )
    if tracked in ("importBlocked", "failedPending", "failed") or status == "failed":
        return "problem", reason or "failed"
    if status == "completed" or tracked in ("importPending", "importing", "imported"):
        return "importing", ""
    if "stalled" in reason or "downloading metadata" in reason:
        return "connecting", reason
    if status == "downloading":
        return "downloading", ""
    if status in ("warning", "downloadClientUnavailable"):
        return "problem", reason or status
    return "waiting", reason


@dataclass
class Download:
    """One torrent. A season in one torrent is several items in Sonarr's queue, but one of these."""

    kind: str
    tmdb_id: int
    title: str
    state: str = ""  # what is shown; "" until the first look
    reason: str = ""
    since: datetime | None = None  # when `state` began
    raw: str = ""
    raw_at: float = 0.0
    first_at: float = 0.0
    seen_at: float = 0.0
    points: list[tuple[float, int]] = field(default_factory=list)  # (when, bytes left), at changes

    def turn(self, raw: str, now: float) -> bool:
        """Take in what the queue says now. True when the state that is shown changed."""
        if raw != self.raw:
            self.raw, self.raw_at = raw, now
        if raw == self.state:
            return False
        hold = 0.0
        if raw == "problem":
            hold = HOLD_PROBLEM
        elif self.state == "downloading" and raw in ("connecting", "waiting"):
            hold = HOLD_STALL
        if now - self.raw_at < hold:
            if self.state:
                return False
            raw = "waiting"  # brand new and already complaining: give it a moment
        self.state = raw
        if raw == "downloading":  # the wait before it does not count for the speed
            self.points, self.first_at = self.points[-1:], now
        return True

    def measure(self, left: int, now: float) -> None:
        if not self.points or self.points[-1][1] != left:
            self.points.append((now, left))
        self.points = [p for p in self.points[:-1] if now - p[0] <= WINDOW] + self.points[-1:]

    def speed(self, now: float) -> int | None:
        """Bytes per second, or None while it is too early to say. Radarr does not report it."""
        if len(self.points) < 2:
            return 0 if now - self.first_at >= WINDOW / 2 else None
        (t0, left0), (t1, left1) = self.points[0], self.points[-1]
        until = now if now - t1 > WINDOW / 3 else t1  # nothing came in lately: count that time too
        return max(0, int((left0 - left1) / (until - t0)))


class Watcher:
    def __init__(self, arrs: dict[str, ArrClient], session, clock=time.monotonic):
        """arrs: "movie" -> Radarr, "tv" -> Sonarr."""
        self._arrs, self._session, self._clock = arrs, session, clock
        self._known: dict[str, Download] = {}
        self._shown: dict[str, dict[int, list[dict]]] = {}
        self._read_at: dict[str, float] = {}
        self._watched_at = float("-inf")
        self._wake, self._stop = threading.Event(), threading.Event()

    # --- for the pages ---
    def entries(self, kind: str, tmdb_id: int) -> tuple[dict, ...] | None:
        """The downloads of a title, shaped like Seerr's downloadStatus. None: nothing fresh, ask Seerr."""
        if self._clock() - self._read_at.get(kind, float("-inf")) > FRESH:
            return None
        return tuple(self._shown[kind].get(tmdb_id, ()))

    def watch(self) -> None:
        """Someone is looking at a request that is on its way."""
        idle = self._clock() - self._watched_at > WATCHED
        self._watched_at = self._clock()
        if idle:
            self._wake.set()

    # --- the thread ---
    def start(self) -> None:
        threading.Thread(target=self._run, name="downloads", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _run(self) -> None:
        ready = False
        while not self._stop.is_set():
            try:
                if not ready:
                    self.resume()
                    ready = True
                self.look()
            except Exception:  # whatever it is, the next look must come
                log.exception("looking at the downloads failed")
            watched = self._clock() - self._watched_at <= WATCHED
            self._wake.wait(BUSY if watched else IDLE)
            self._wake.clear()

    def resume(self) -> None:
        """After a restart: go on where the history stopped, and drop what is too old."""
        now = self._clock()
        with self._session() as db:
            db.execute(delete(DownloadEvent).where(DownloadEvent.at < datetime.now(UTC) - KEEP))
            last = select(func.max(DownloadEvent.id)).group_by(DownloadEvent.download_id)
            for e in db.scalars(select(DownloadEvent).where(DownloadEvent.id.in_(last))):
                if e.download_id and e.state not in ENDED:
                    known = Download(e.kind, e.tmdb_id, e.title, e.state, e.detail, e.at)
                    known.first_at = known.seen_at = now
                    self._known[e.download_id] = known
            db.commit()

    def look(self) -> None:
        watched = self._clock() - self._watched_at <= WATCHED
        for kind, arr in self._arrs.items():
            try:
                if watched:
                    arr.refresh_downloads()  # else Radarr itself asks qBittorrent less often
                records = arr.queue()
            except ArrError as exc:
                log.warning("queue not read: %s", exc)
                continue
            self._take(kind, arr, records)

    def _take(self, kind: str, arr: ArrClient, records: list[dict]) -> None:
        now, events = self._clock(), []
        shown: dict[int, list[dict]] = {}
        item_key = "movie" if kind == "movie" else "series"
        torrents = {r.get("downloadId") or f"queue-{r.get('id')}": r for r in reversed(records)}
        for key, rec in torrents.items():
            item = rec.get(item_key) or {}
            if not item.get("tmdbId"):
                continue
            d = self._known.get(key)
            if d is None:
                d = Download(kind, item["tmdbId"], item.get("title") or "", first_at=now)
                self._known[key] = d
                events.append((key, d, "found", rec.get("title") or ""))
            d.seen_at = now
            size, left = int(rec.get("size") or 0), int(rec.get("sizeleft") or 0)
            d.measure(left, now)
            raw, reason = raw_state(rec)
            if d.turn(raw, now):
                d.since, d.reason = datetime.now(UTC), reason
                done = f"{percent(size, left)}% of {human_size(size)}" if size else ""
                events.append((key, d, d.state, reason or done))
            shown.setdefault(d.tmdb_id, []).append(
                {
                    "size": size,
                    "sizeLeft": left,
                    "timeLeft": rec.get("timeleft"),
                    "state": d.state,
                    "speed": d.speed(now) if d.state == "downloading" else None,
                    "quiet": d.state == "connecting"
                    and d.since is not None
                    and datetime.now(UTC) - d.since > QUIET,
                }
            )
        self._shown[kind], self._read_at[kind] = shown, now
        for key, d in list(self._known.items()):
            if d.kind == kind and key not in torrents and now - d.seen_at > MISSING:
                try:
                    state, detail = arr.outcome(key)
                except ArrError:
                    continue  # ask again at the next look
                events.append((key, d, state, detail))
                del self._known[key]
        if events:
            with self._session() as db:
                for key, d, state, detail in events:
                    record(db, d.kind, d.tmdb_id, d.title, state, detail, key)
                db.commit()


def record(
    db, kind: str, tmdb_id: int, title: str, state: str, detail: str = "", key: str | None = None
) -> None:
    """Add a line to the history (the caller commits), and to the log of the pod."""
    db.add(
        DownloadEvent(
            kind=kind,
            tmdb_id=tmdb_id,
            title=title[:200],
            state=state,
            detail=detail[:300],
            download_id=key[:80] if key else None,
        )
    )
    log.info("%s %s %r: %s %s", kind, tmdb_id, title, state, detail)


def history(db, kind: str, tmdb_id: int, limit: int = 40) -> list[DownloadEvent]:
    """The latest events of a title, oldest first."""
    q = select(DownloadEvent).where(DownloadEvent.kind == kind, DownloadEvent.tmdb_id == tmdb_id)
    return list(db.scalars(q.order_by(DownloadEvent.id.desc()).limit(limit)))[::-1]
