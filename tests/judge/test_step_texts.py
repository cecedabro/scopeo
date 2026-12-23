"""Judge tests for tasks D01-D07 (app/services/texts.py). Human-owned."""

import pytest

from app.services.texts import (
    pick_language,
    translate_action,
    translate_eta,
    translate_label,
    translate_relative,
    translate_summary,
    ui_text,
)


@pytest.mark.task("D01")
@pytest.mark.parametrize(
    "header,expected",
    [
        (None, "en"),
        ("", "en"),
        ("nl", "nl"),
        ("nl-BE,nl;q=0.9,en;q=0.8", "nl"),
        ("en-US,en;q=0.9,nl;q=0.8", "en"),
        ("fr;q=0.9,nl;q=0.5", "nl"),
        ("fr,de", "en"),
        ("*", "en"),
        ("NL-nl", "nl"),
        ("en;q=0.5,nl;q=0.7", "nl"),
        ("nl;q=0,en;q=0.1", "en"),
        ("nl;q=abc,en;q=0.1", "en"),
        ("nl;q=0.8, en;q=0.8", "nl"),  # tie: first wins
        ("en;q=0.8, nl;q=0.8", "en"),
        ("de, nl ; q=0.4", "nl"),
    ],
)
def test_d01_pick_language(header, expected):
    assert pick_language(header) == expected


@pytest.mark.task("D01")
def test_d01_supported_argument():
    assert pick_language("nl,en;q=0.5", ("en",)) == "en"
    assert pick_language("de", ("de", "en")) == "de"


LABELS = {
    "Ready to watch": "Klaar om te kijken",
    "Declined": "Afgewezen",
    "Waiting for approval": "Wacht op goedkeuring",
    "Downloading": "Wordt gedownload",
    "Almost ready": "Bijna klaar",
    "Problem, looking into it": "Probleem, wordt uitgezocht",
    "Waiting to start": "Wacht om te beginnen",
    "Partly ready": "Deels klaar",
    "Looking for a download": "Download wordt gezocht",
    "Requested": "Aangevraagd",
}


@pytest.mark.task("D02")
def test_d02_translate_label():
    for en, nl in LABELS.items():
        assert translate_label(en, "nl") == nl
        assert translate_label(en, "en") == en
        assert translate_label(en, "fr") == en
    assert translate_label("Something new", "nl") == "Something new"


@pytest.mark.task("D03")
def test_d03_translate_action():
    pairs = {
        "Request": "Aanvragen",
        "Already requested": "Al aangevraagd",
        "On its way": "Onderweg",
        "Partly available": "Deels beschikbaar",
        "Ready to watch": "Klaar om te kijken",
    }
    for en, nl in pairs.items():
        assert translate_action(en, "nl") == nl
        assert translate_action(en, "en") == en
    assert translate_action("Other", "nl") == "Other"


KEYS = [
    "your_requests",
    "search",
    "sign_out",
    "sign_in",
    "password",
    "requested_ok",
    "nothing_found",
    "type_two",
    "movie",
    "series",
    "previous",
    "next",
    "request",
    "reload",
    "try_again",
    "search_label",
]


@pytest.mark.task("D04")
def test_d04_ui_text():
    assert ui_text("your_requests", "en") == "Your requests"
    assert ui_text("your_requests", "nl") == "Jouw aanvragen"
    assert ui_text("sign_in", "nl") == "Inloggen"
    assert ui_text("password", "nl") == "Wachtwoord"
    assert ui_text("movie", "nl") == "Film" and ui_text("series", "nl") == "Serie"
    assert (
        ui_text("requested_ok", "en")
        == "Requested. Follow it here. When it is ready, you will find it in Jellyfin."
    )
    assert (
        ui_text("requested_ok", "nl")
        == "Aangevraagd. Je kunt het hier volgen. Als het klaar is, staat het in Jellyfin."
    )
    assert ui_text("try_again", "nl") == (
        "De bibliotheek antwoordt nu niet. Probeer het over een minuut opnieuw."
    )
    assert ui_text("nothing_found", "nl") == "Niets gevonden. Probeer een andere spelling."
    assert ui_text("type_two", "nl") == "Typ minstens twee letters."
    assert ui_text("reload", "nl") == "Laad de pagina opnieuw om te verversen."
    assert ui_text("search_label", "nl") == "Film of serie"
    assert ui_text("previous", "nl") == "Vorige" and ui_text("next", "nl") == "Volgende"
    assert ui_text("request", "nl") == "Aanvragen" and ui_text("search", "nl") == "Zoeken"
    assert ui_text("sign_out", "nl") == "Uitloggen"
    for key in KEYS:
        assert ui_text(key, "en") != key and ui_text(key, "nl") != key
        assert ui_text(key, "de") == ui_text(key, "en")
    assert ui_text("no_such_key", "nl") == "no_such_key"


@pytest.mark.task("D05")
@pytest.mark.parametrize(
    "eta,expected",
    [
        ("less than a minute", "minder dan een minuut"),
        ("more than a day", "meer dan een dag"),
        ("about 5 min", "ongeveer 5 min"),
        ("about 2 h", "ongeveer 2 u"),
        ("about 2 h 5 min", "ongeveer 2 u 5 min"),
        (None, None),
        ("soon", "soon"),
    ],
)
def test_d05_translate_eta(eta, expected):
    assert translate_eta(eta, "nl") == expected
    assert translate_eta(eta, "en") == eta


@pytest.mark.task("D06")
@pytest.mark.parametrize(
    "text,expected",
    [
        ("just now", "zojuist"),
        ("yesterday", "gisteren"),
        ("5 min ago", "5 min geleden"),
        ("3 h ago", "3 u geleden"),
        ("12 days ago", "12 dagen geleden"),
        ("2026-11-21", "2026-11-21"),
        ("whenever", "whenever"),
        (None, None),
    ],
)
def test_d06_translate_relative(text, expected):
    assert translate_relative(text, "nl") == expected
    assert translate_relative(text, "en") == text


@pytest.mark.task("D07")
@pytest.mark.parametrize(
    "text,expected",
    [
        ("No requests yet.", "Nog geen aanvragen."),
        ("1 request", "1 aanvraag"),
        ("2 requests", "2 aanvragen"),
        ("3 requests, 1 downloading, 1 ready", "3 aanvragen, 1 bezig met downloaden, 1 klaar"),
        ("1 request, 1 ready", "1 aanvraag, 1 klaar"),
        ("4 requests, 2 downloading", "4 aanvragen, 2 bezig met downloaden"),
        ("something else", "something else"),
    ],
)
def test_d07_translate_summary(text, expected):
    assert translate_summary(text, "nl") == expected
    assert translate_summary(text, "en") == text
