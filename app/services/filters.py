"""Filters for search results and a statistics line, pure functions (agent task file: D12-D16)."""

from app.clients.types import SearchResult


def parse_kind(raw: str | None) -> str:
    """TODO (task D12). "movie" or "tv" exactly (no stripping, no capitals) -> that text; anything else
    (None, "", "all", "Movie") -> "all"."""
    if raw in ("movie", "tv"):
        return raw
    return "all"


def parse_flag(raw: str | None) -> bool:
    """TODO (task D13). True for a checked box. A str that, stripped and lower-cased, is "1", "on",
    "true" or "yes" -> True. Everything else (None, "", "0", "off", numbers) -> False."""
    if not isinstance(raw, str):
        return False
    return raw.strip().lower() in ("1", "on", "true", "yes")


def filter_results(
    results: list[SearchResult], kind: str, hide_available: bool
) -> list[SearchResult]:
    """Keep the order and drop results.

    1. kind "movie" or "tv": keep only results with that media_type. Any other kind ("all"): keep every type.
    2. hide_available True: also drop results whose status is "available".
    """
    out: list[SearchResult] = []
    for r in results:
        if kind in ("movie", "tv") and r.media_type != kind:
            continue
        if hide_available and r.status == "available":
            continue
        out.append(r)
    return out


def dedupe_results(results: list[SearchResult]) -> list[SearchResult]:
    """Remove repeats: results with the same (media_type, tmdb_id) count as one.
    Keep the first of each, in the original order."""
    seen: set[tuple[str, int]] = set()
    out: list[SearchResult] = []
    for r in results:
        key = (r.media_type, r.tmdb_id)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def invite_stats(states: list[str]) -> str:
    """One line about invites for the admin. `states` has one of "used", "open",
    "expired", "revoked" per invite.

    1. No invites -> "No invites yet."
    2. Otherwise f"{n} invite" and add "s" unless n == 1, then ": " and the non-zero counts joined
       by ", " as f"{count} {state}" in the order used, open, expired, revoked.
       Example: "5 invites: 3 used, 1 open, 1 revoked". Unknown states count toward n but are not listed.
    """
    if not states:
        return "No invites yet."
    n = len(states)
    known_order = ("used", "open", "expired", "revoked")
    parts: list[str] = []
    for state in known_order:
        count = sum(1 for s in states if s == state)
        if count:
            parts.append(f"{count} {state}")
    label = "invite" if n == 1 else "invites"
    if parts:
        return f"{n} {label}: {', '.join(parts)}"
    return f"{n} {label}"


NOISE = {10763, 10764, 10766, 10767}  # TMDB genres news, reality, soap and talk


def without_noise(results: list[SearchResult]) -> list[SearchResult]:
    """Drop daily talk shows, news, reality and soaps: they top every popularity list."""
    return [r for r in results if not (r.media_type == "tv" and NOISE & set(r.genre_ids))]


def not_seen(results: list[SearchResult], seen: set[tuple[str, int]]) -> list[SearchResult]:
    """Results not in `seen`, which is updated: a title shows in one row of the page only."""
    fresh = [r for r in results if (r.media_type, r.tmdb_id) not in seen]
    seen.update((r.media_type, r.tmdb_id) for r in fresh)
    return fresh


def looser_queries(query: str) -> list[str]:
    """Shorter searches to try when a query finds nothing (often a typing error near the end; TMDB
    does match the beginning of a word): cut the last word twice, then leave it out."""
    *first, last = query.split()
    tries = []
    if len(last) >= 5:
        tries = [last[:-3], last[: max(3, len(last) // 2)]]
    out = [" ".join([*first, t]) for t in tries if len(t) >= 3]
    if first:
        out.append(" ".join(first))
    return list(dict.fromkeys(q for q in out if len(q) >= 3))
