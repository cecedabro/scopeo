"""Titles to show under the search box while someone types, pure functions. TMDB's own search is no use
for one or two letters ("c" gives "C.I.D." and "C ce soir"), so those come from a list of well-known
titles."""

import re
import unicodedata

from app.clients.types import SearchResult
from app.services.filters import dedupe_results

LIMIT = 7
_ARTICLES = re.compile(r"^(the|an?|de|het|een) ")


def plain(text: str) -> str:
    """Lower case, no accents, no punctuation: "Amélie!" -> "amelie"."""
    flat = unicodedata.normalize("NFKD", text.casefold())
    flat = "".join(c for c in flat if not unicodedata.combining(c)).replace("'", "")
    return " ".join(re.sub(r"[^\w]+", " ", flat).split())


def _rank(title: str, query: str) -> int | None:
    """0: the title starts with it ("the" does not count), 1: a later word does, None: no match."""
    name = plain(title)
    if name.startswith(query) or _ARTICLES.sub("", name).startswith(query):
        return 0
    return 1 if len(query) >= 2 and f" {query}" in f" {name}" else None


def matches(known: list[SearchResult], query: str) -> list[SearchResult]:
    """Known titles (best known first) that match what was typed so far."""
    wanted = plain(query)
    if not wanted:
        return []
    ranked = []
    for r in known:
        ranks = [_rank(t, wanted) for t in (r.title, r.dutch_title) if t]
        ranks = [n for n in ranks if n is not None]
        if ranks:
            ranked.append((min(ranks), r))
    return [r for _, r in sorted(ranked, key=lambda pair: pair[0])]


def combine(known: list[SearchResult], found: list[SearchResult]) -> list[SearchResult]:
    """Known titles first, then what the search found, without repeats."""
    return dedupe_results([*known, *found])[:LIMIT]


def mix(*lists: list[SearchResult]) -> list[SearchResult]:
    """Take turns from several lists, so films and series both come early."""
    longest = max((len(x) for x in lists), default=0)
    return dedupe_results([x[i] for i in range(longest) for x in lists if i < len(x)])
