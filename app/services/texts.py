"""Dutch and English texts for the pages, pure functions (agent task file: D01-D07).
The pages use English by default; "nl" is Dutch. Any other language counts as English."""

import re  # noqa: F401  (D06 and D07 may use it)

LANGS = ("en", "nl")


def pick_language(accept_language: str | None, supported: tuple[str, ...] = LANGS) -> str:
    """The page language from an Accept-Language header such as "nl-BE,nl;q=0.9,en;q=0.8".

    1. None or "" -> "en".
    2. Split on ",". For each item: the tag is the part before ";", lower-cased, and only the part
       before the first "-" counts ("nl-BE" -> "nl"). q is 1.0 unless the item has "q=<number>" (a q
       that is not a number counts as 0).
    3. Only tags in `supported` count, and only with q > 0. Return the tag with the highest q; on a tie
       the first one wins. Nothing usable (for example "fr,de" or "*") -> "en".
    """
    if not accept_language:
        return "en"

    candidates: list[tuple[float, int, str]] = []

    for idx, item in enumerate(accept_language.split(",")):
        # tag part: before ";"
        part = item.split(";")[0].strip()
        # lower-case
        tag = part.lower()
        # only before first "-"
        if "-" in tag:
            tag = tag.split("-")[0]

        # parse q
        q = 1.0
        q_str = ""
        for seg in item.split(";")[1:]:
            seg = seg.strip()
            if seg.lower().startswith("q="):
                q_str = seg[2:].strip()
                break
        if q_str:
            try:
                q = float(q_str)
            except ValueError:
                q = 0.0

        if q > 0 and tag in supported:
            candidates.append((-q, idx, tag))

    if not candidates:
        return "en"

    candidates.sort()
    return candidates[0][2]


def translate_label(label: str, lang: str) -> str:
    """The request label in Dutch when lang == "nl", otherwise unchanged.

    Dutch table (unknown label: return it unchanged):
    "Ready to watch" -> "Klaar om te kijken"; "Declined" -> "Afgewezen";
    "Waiting for approval" -> "Wacht op goedkeuring"; "Downloading" -> "Wordt gedownload";
    "Almost ready" -> "Bijna klaar"; "Problem, looking into it" -> "Probleem, wordt uitgezocht";
    "Waiting to start" -> "Wacht om te beginnen"; "Partly ready" -> "Deels klaar";
    "Searching for a source" -> "Bron wordt gezocht"; "Requested" -> "Aangevraagd".
    """
    if lang != "nl":
        return label

    _LABELS = {
        "Ready to watch": "Klaar om te kijken",
        "Declined": "Afgewezen",
        "Waiting for approval": "Wacht op goedkeuring",
        "Downloading": "Wordt gedownload",
        "Almost ready": "Bijna klaar",
        "Problem, looking into it": "Probleem, wordt uitgezocht",
        "Waiting to start": "Wacht om te beginnen",
        "Partly ready": "Deels klaar",
        "Searching for a source": "Bron wordt gezocht",
        "Requested": "Aangevraagd",
    }
    return _LABELS.get(label, label)


def translate_action(text: str, lang: str) -> str:
    """The search result button text in Dutch when lang == "nl", otherwise unchanged.

    "Request" -> "Aanvragen"; "Already requested" -> "Al aangevraagd"; "On its way" -> "Onderweg";
    "Partly available" -> "Deels beschikbaar"; "Ready to watch" -> "Klaar om te kijken".
    Any other text is returned unchanged.
    """
    if lang != "nl":
        return text

    _ACTIONS = {
        "Request": "Aanvragen",
        "Already requested": "Al aangevraagd",
        "On its way": "Onderweg",
        "Partly available": "Deels beschikbaar",
        "Ready to watch": "Klaar om te kijken",
    }
    return _ACTIONS.get(text, text)


def ui_text(key: str, lang: str) -> str:
    """Return a fixed page text by key: English, or Dutch when lang == "nl".

    Look up the key in the module-level dict `_UI` which holds (English, Dutch) pairs.
    An unknown key returns the key unchanged.
    """
    _UI = {
        "your_requests": ("Your requests", "Jouw aanvragen"),
        "search": ("Search", "Zoeken"),
        "sign_out": ("Sign out", "Uitloggen"),
        "sign_in": ("Sign in", "Inloggen"),
        "password": ("Password", "Wachtwoord"),
        "requested_ok": (
            "Requested. It shows up here as soon as it is approved.",
            "Aangevraagd. Het verschijnt hier zodra het is goedgekeurd.",
        ),
        "nothing_found": (
            "Nothing found. Try another spelling.",
            "Niets gevonden. Probeer een andere spelling.",
        ),
        "type_two": (
            "Type at least two letters.",
            "Typ minstens twee letters.",
        ),
        "movie": ("Movie", "Film"),
        "series": ("Series", "Serie"),
        "previous": ("Previous", "Vorige"),
        "next": ("Next", "Volgende"),
        "request": ("Request", "Aanvragen"),
        "reload": (
            "Reload the page to refresh.",
            "Laad de pagina opnieuw om te verversen.",
        ),
        "try_again": (
            "The library is not answering right now. Try again in a minute.",
            "De bibliotheek antwoordt nu niet. Probeer het over een minuut opnieuw.",
        ),
        "search_label": ("Movie or series", "Film of serie"),
    }
    pair = _UI.get(key)
    if pair is None:
        return key
    return pair[1] if lang == "nl" else pair[0]


def translate_eta(eta: str | None, lang: str) -> str | None:
    """Translate eta text to Dutch when lang == "nl"; None stays None.

    1. "less than a minute" -> "minder dan een minuut"; "more than a day" -> "meer dan een dag".
    2. A text starting with "about " -> "ongeveer " + the rest, where every " h" becomes " u"
       ("about 2 h 5 min" -> "ongeveer 2 u 5 min", "about 5 min" -> "ongeveer 5 min").
    3. Anything else, or lang not "nl": unchanged.
    """
    if lang != "nl" or eta is None:
        return eta

    if eta == "less than a minute":
        return "minder dan een minuut"
    if eta == "more than a day":
        return "meer dan een dag"
    if eta.startswith("about "):
        return "ongeveer " + eta[6:].replace(" h", " u")

    return eta


def translate_relative(text: str | None, lang: str) -> str | None:
    """The text of relative_time() in Dutch when lang == "nl"; None stays None.

    "just now" -> "zojuist"; "yesterday" -> "gisteren"; "{n} min ago" -> "{n} min geleden";
    "{n} h ago" -> "{n} u geleden"; "{n} days ago" -> "{n} dagen geleden" (n is whole digits).
    A date like "2026-11-21" and anything else stay unchanged, and so does everything when lang is not "nl".
    """
    if lang != "nl" or text is None:
        return text

    _RELT = {
        "just now": "zojuist",
        "yesterday": "gisteren",
    }
    if text in _RELT:
        return _RELT[text]

    for suffix, nl_suffix in [
        (" min ago", " min geleden"),
        (" h ago", " u geleden"),
        (" days ago", " dagen geleden"),
    ]:
        if text.endswith(suffix):
            n = text[: -len(suffix)]
            if n.isdigit():
                return f"{n}{nl_suffix}"

    return text


def translate_summary(text: str, lang: str) -> str:
    """The text of summary_line() in Dutch when lang == "nl", otherwise unchanged.

    1. "No requests yet." -> "Nog geen aanvragen."
    2. "{n} request" / "{n} requests" optionally followed by ", {k} downloading" and then optionally
        ", {k} ready" -> "{n} aanvraag" (n == 1) or "{n} aanvragen", then ", {k} bezig met downloaden"
        and ", {k} klaar". Example: "3 requests, 1 downloading, 1 ready" ->
        "3 aanvragen, 1 bezig met downloaden, 1 klaar".
    3. Anything that does not fit: unchanged.
    """
    if lang != "nl":
        return text

    _SUMMARIES = {
        "No requests yet.": "Nog geen aanvragen.",
    }
    if text in _SUMMARIES:
        return _SUMMARIES[text]

    m = re.fullmatch(r"(\d+) requests?(?:, (\d+) downloading)?(?:, (\d+) ready)?", text)
    if not m:
        return text

    n, k_down, k_ready = m.group(1), m.group(2), m.group(3)
    word = "aanvraag" if n == "1" else "aanvragen"
    result = f"{n} {word}"
    if k_down:
        result += f", {k_down} bezig met downloaden"
    if k_ready:
        result += f", {k_ready} klaar"
    return result
