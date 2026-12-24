"""Download progress helpers, pure functions (agent task file: A04-A08).
An "entry" is one item of Seerr's `media.downloadStatus`, e.g.
{"size": 8709331129, "sizeLeft": 6498271232, "status": "downloading", "timeLeft": "02:31:54"}."""

import re


def percent(size: int, size_left: int) -> int:
    """TODO (task A04). Whole percent downloaded, rounded down, always between 0 and 100.

    1. If size is 0 or negative return 0.
    2. done = (size - size_left) * 100 // size.
    3. Clamp to 0..100 (size_left may be larger than size or negative).
    """
    if size <= 0:
        return 0
    done = (size - size_left) * 100 // size
    return max(0, min(100, done))


def exact_percent(size: int, size_left: int) -> float:
    """As percent(), with two decimals: the bar moves with it, whole percents would make it jump."""
    if size <= 0:
        return 0.0
    return round(max(0.0, min(100.0, (size - size_left) * 100 / size)), 2)


def download_state(entry: dict) -> str:
    """One of "downloading", "importing", "connecting", "waiting", "problem".

    0. An entry of services/downloads.py knows better and says so itself: entry["state"].

    1. status = entry.get("status", "").
    2. "importing" if status == "completed", or if entry has a truthy "size" and entry.get("sizeLeft") == 0.
    3. "downloading" if status == "downloading".
    4. "connecting" if status is "warning": nearly always a torrent nobody is connected to yet.
    5. "problem" if status is "failed" or "downloadClientUnavailable".
    6. everything else (paused, queued, delay, unknown, empty entry) -> "waiting".
    """
    if entry.get("state"):
        return entry["state"]
    status = entry.get("status", "")
    if status == "completed" or (entry.get("size") and entry.get("sizeLeft") == 0):
        return "importing"
    if status == "downloading":
        return "downloading"
    if status in ("warning", "connecting"):
        return "connecting"
    if status in ("failed", "downloadClientUnavailable"):
        return "problem"
    return "waiting"


def pick_download(entries: list[dict]) -> dict | None:
    """Choose the entry to show when a request has several.

    1. No entries -> None.
    2. If any entry has download_state "downloading", return the one with the largest "sizeLeft"
       (missing counts as 0).
    3. Otherwise return the first entry. Return the entry object itself, not a copy.
    """
    if not entries:
        return None
    running = [e for e in entries if download_state(e) == "downloading"]
    if running:
        return max(running, key=lambda e: e.get("sizeLeft") or 0)
    return entries[0]


def eta_text(time_left: str | None) -> str | None:
    """Turn Seerr's "HH:MM:SS" into plain English, or None.

    1. None, "" or anything that is not three digit groups split by ":" -> None.
    2. hours >= 24 -> "more than a day".
    3. hours == 0 and minutes == 0 -> "less than a minute".
    4. hours == 0 -> "about {minutes} min".
    5. minutes == 0 -> "about {hours} h"; otherwise "about {hours} h {minutes} min".
    """
    if not time_left or not isinstance(time_left, str):
        return None
    if re.fullmatch(r"\d+\.\d+:\d+:\d+", time_left):  # days in front
        return "more than a day"
    parts = time_left.split(":")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    hours, minutes = int(parts[0]), int(parts[1])
    if hours >= 24:
        return "more than a day"
    if hours == 0 and minutes == 0:
        return "less than a minute"
    if hours == 0:
        return f"about {minutes} min"
    if minutes == 0:
        return f"about {hours} h"
    return f"about {hours} h {minutes} min"


def human_size(n: int) -> str:
    """Bytes as text with 1024-based units.

    1. n < 1024 -> f"{n} B".
    2. Otherwise divide by 1024 repeatedly through KB, MB, GB, TB and stop at the first unit where the
       value is below 1024 (TB has no limit). Format with one decimal: "1.5 KB", "8.1 GB".
    """
    if n < 1024:
        return f"{n} B"
    units = ["KB", "MB", "GB", "TB"]
    value = n
    for unit in units:
        value = value / 1024
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
