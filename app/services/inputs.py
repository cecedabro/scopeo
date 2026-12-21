"""Cleaning of what a person types or submits, pure functions (agent task file: B01-B03)."""

import unicodedata  # noqa: F401  (B01 may use it)


def clean_query(raw: str | None) -> str | None:
    """Clean a search query.

    1. Not a str (None, number) -> None.
    2. Replace every control character (unicodedata.category starts with "C", for example newline,
       tab, NUL) by a space.
    3. Collapse every run of whitespace into one space and strip both ends.
    4. Keep at most the first 100 characters, then strip again.
    5. Fewer than 2 characters left -> None, else the text.
    """
    if not isinstance(raw, str):
        return None
    text = "".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in raw)
    import re

    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 2:
        return None
    text = text[:100].strip()
    if len(text) < 2:
        return None
    return text


def parse_tmdb_id(raw: str | None) -> int | None:
    """A TMDB id from a form field.

    1. Not a str -> None. Strip spaces from both ends first.
    2. Only the ASCII digits 0-9 are allowed (not "-1", "1.5", "１２", "1e3", "" or "0x10").
       Use a check on each character, not str.isdigit (it accepts other scripts).
    3. More than 7 characters -> None.
    4. The number must be between 1 and 9999999 inclusive, else None. Return it as int.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) > 7:
        return None
    if not all(c in "0123456789" for c in text):
        return None
    n = int(text)
    if n < 1 or n > 9999999:
        return None
    return n


def parse_media_type(raw: str | None) -> str | None:
    """ "movie" or "tv" exactly (no stripping, no capitals), else None."""
    if raw == "movie":
        return "movie"
    if raw == "tv":
        return "tv"
    return None
