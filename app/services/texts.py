"""Dutch and English page texts, pure functions. "nl" is Dutch; every other language is English."""

import re
from datetime import date

from app.services.present import bar_text
from app.services.release import date_text

LANGS = ("en", "nl")

_LABELS = {
    "Ready to watch": "Klaar om te kijken",
    "Declined": "Afgewezen",
    "Waiting for approval": "Wacht op goedkeuring",
    "Downloading": "Wordt gedownload",
    "Almost ready": "Bijna klaar",
    "Problem, looking into it": "Probleem, wordt uitgezocht",
    "Waiting to start": "Wacht om te beginnen",
    "Connecting": "Verbinding maken",
    "Partly ready": "Deels klaar",
    "Looking for a download": "Download wordt gezocht",
    "Requested": "Aangevraagd",
}
_ACTIONS = {
    "Request": "Aanvragen",
    "Already requested": "Al aangevraagd",
    "On its way": "Onderweg",
    "Partly available": "Deels beschikbaar",
    "Ready to watch": "Klaar om te kijken",
}
_UI = {
    "your_requests": ("Your requests", "Jouw aanvragen"),
    "search": ("Search", "Zoeken"),
    "sign_out": ("Sign out", "Uitloggen"),
    "sign_in": ("Sign in", "Inloggen"),
    "password": ("Password", "Wachtwoord"),
    "requested_ok": (
        "Requested. Follow it here. When it is ready, you will find it in Jellyfin.",
        "Aangevraagd. Je kunt het hier volgen. Als het klaar is, staat het in Jellyfin.",
    ),
    "nothing_found": (
        "Nothing found. Try another spelling.",
        "Niets gevonden. Probeer een andere spelling.",
    ),
    "type_two": ("Type at least two letters.", "Typ minstens twee letters."),
    "movie": ("Movie", "Film"),
    "series": ("Series", "Serie"),
    "previous": ("Previous", "Vorige"),
    "next": ("Next", "Volgende"),
    "request": ("Request", "Aanvragen"),
    "reload": ("Reload the page to refresh.", "Laad de pagina opnieuw om te verversen."),
    "try_again": (
        "The library is not answering right now. Try again in a minute.",
        "De bibliotheek antwoordt nu niet. Probeer het over een minuut opnieuw.",
    ),
    "search_label": ("Movie or series", "Film of serie"),
}


def pick_language(accept_language: str | None, supported: tuple[str, ...] = LANGS) -> str:
    if not accept_language:
        return "en"
    best, best_q = "en", 0.0
    for item in accept_language.split(","):
        pieces = item.strip().split(";")
        tag = pieces[0].strip().lower().split("-")[0]
        q = 1.0
        for p in pieces[1:]:
            p = p.strip()
            if p.startswith("q="):
                try:
                    q = float(p[2:])
                except ValueError:
                    q = 0.0
        if tag in supported and q > best_q:
            best, best_q = tag, q
    return best


def translate_label(label: str, lang: str) -> str:
    return _LABELS.get(label, label) if lang == "nl" else label


def translate_action(text: str, lang: str) -> str:
    return _ACTIONS.get(text, text) if lang == "nl" else text


def ui_text(key: str, lang: str) -> str:
    pair = _UI.get(key)
    if pair is None:
        return key
    return pair[1] if lang == "nl" else pair[0]


def translate_eta(eta: str | None, lang: str) -> str | None:
    if eta is None or lang != "nl":
        return eta
    if eta == "less than a minute":
        return "minder dan een minuut"
    if eta == "more than a day":
        return "meer dan een dag"
    if eta.startswith("about "):
        return "ongeveer " + eta[6:].replace(" h", " u")
    return eta


def translate_relative(text: str | None, lang: str) -> str | None:
    if text is None or lang != "nl":
        return text
    if text == "just now":
        return "zojuist"
    if text == "yesterday":
        return "gisteren"
    m = re.fullmatch(r"(\d+) (min|h|days) ago", text)
    if m:
        unit = {"min": "min", "h": "u", "days": "dagen"}[m.group(2)]
        return f"{m.group(1)} {unit} geleden"
    return text


def translate_summary(text: str, lang: str) -> str:
    if lang != "nl":
        return text
    if text == "No requests yet.":
        return "Nog geen aanvragen."
    m = re.fullmatch(r"(\d+) requests?(?:, (\d+) downloading)?(?:, (\d+) ready)?", text)
    if not m:
        return text
    n = int(m.group(1))
    out = f"{n} aanvraag" if n == 1 else f"{n} aanvragen"
    if m.group(2):
        out += f", {m.group(2)} bezig met downloaden"
    if m.group(3):
        out += f", {m.group(3)} klaar"
    return out


# Page texts added when the pages were wired up (English, Dutch).
_UI.update(
    {
        "sign_in_as": ("Sign in as", "Log in als"),
        "jellyfin_password": ("with your Jellyfin password.", "met je Jellyfin-wachtwoord."),
        "movies": ("Movies", "Films"),
        "series_plural": ("Series", "Series"),
        "everything": ("Everything", "Alles"),
        "hide_available": ("Hide what I can already watch", "Verberg wat ik al kan kijken"),
        "quality": ("Quality", "Kwaliteit"),
        "quality_hint": (
            "If this quality does not exist, we take a lower one. 4K files are much bigger.",
            "Bestaat deze kwaliteit niet, dan nemen we een lagere. 4K-bestanden zijn veel groter.",
        ),
        "choose_seasons": ("Choose seasons", "Kies seizoenen"),
        "request_seasons": ("Request these seasons", "Vraag deze seizoenen aan"),
        "season": ("Season", "Seizoen"),
        "no_seasons": ("No seasons to choose yet.", "Nog geen seizoenen om te kiezen."),
        "requested_prefix": ("Requested:", "Aangevraagd:"),
        "bad_request": (
            "That request did not look right. Please search again.",
            "Er klopte iets niet aan die aanvraag. Zoek opnieuw.",
        ),
        "pick_season": ("Choose at least one season.", "Kies minstens een seizoen."),
        "quota": (
            "That did not work. You may have used up your requests for now. Ask Cédric.",
            "Dat lukte niet. Misschien zijn je aanvragen voor nu op. Vraag het Cédric.",
        ),
        "request_failed": (
            "Could not send the request. It may already exist. Check your requests.",
            "De aanvraag is niet verstuurd. Misschien bestaat hij al. Kijk bij je aanvragen.",
        ),
    }
)

_ERRORS = {
    "Wrong username or password.": "Onjuiste gebruikersnaam of wachtwoord.",
    "Too many attempts. Try again in a few minutes.": "Te veel pogingen. Probeer het over een paar minuten opnieuw.",
    "Seerr is not reachable right now. Try again later.": "Inloggen lukt nu even niet. Probeer het later opnieuw.",
}


def translate_error(message: str, lang: str) -> str:
    return _ERRORS.get(message, message) if lang == "nl" else message


def translate_season_text(text: str, lang: str) -> str:
    """season_text() in Dutch."""
    if lang != "nl":
        return text
    return (
        text.replace("All seasons", "Alle seizoenen")
        .replace("Seasons", "Seizoenen")
        .replace("Season ", "Seizoen ")
    )


def translate_note(note: str | None, lang: str) -> str | None:
    """download_note() in Dutch."""
    if note is None or lang != "nl":
        return note
    words = {
        "downloading": "bezig",
        "importing": "wordt verwerkt",
        "connecting": "maakt verbinding",
        "waiting": "wachtend",
        "problem": "probleem",
    }
    return re.sub(
        r"\b(downloading|importing|connecting|waiting|problem)\b", lambda m: words[m.group(1)], note
    )


def translate_bar(
    percent: int | None, eta: str | None, size: str | None, speed: str | None, lang: str
) -> str:
    """The text next to a progress bar; bar_text() for English."""
    if lang != "nl":
        return bar_text(percent, eta, size, speed)
    if percent is None:
        return ""
    text = f"{percent}%" + (f" van {size}" if size else "") + (f", {speed}" if speed else "")
    return text + (f", nog {translate_eta(eta, lang)}" if eta else "")


_UI.update(
    {
        "discover": ("Discover", "Ontdekken"),
        "trending": ("Trending now", "Nu populair"),
        "popular_movies": ("Popular movies", "Populaire films"),
        "popular_series": ("Popular series", "Populaire series"),
        "search_placeholder": ("Search movies and series", "Zoek films en series"),
        "results_for": ("Results for", "Resultaten voor"),
        "minutes": ("min", "min"),
        "no_requests": ("Nothing requested yet.", "Nog niets aangevraagd."),
        "auto_refresh": (
            "This page updates by itself.",
            "Deze pagina ververst vanzelf.",
        ),
        "hint_looking": (
            "This usually takes a few minutes. If it stays like this, there is no good copy yet "
            "and we keep looking.",
            "Dit duurt meestal een paar minuten. Blijft dit staan, dan is er nog geen goede versie "
            "en zoeken we door.",
        ),
        "hint_requested": (
            "We are finding a copy now. The download shows here within a minute or two.",
            "We zoeken nu een versie. Binnen een paar minuten zie je hier de download.",
        ),
        "suggestions": ("Suggestions", "Suggesties"),
        "hint_waiting": (
            "Found. The download starts soon.",
            "Gevonden. De download begint zo.",
        ),
        "hint_connecting": (
            "Found. We are connecting to people who share it.",
            "Gevonden. We maken verbinding met mensen die hem delen.",
        ),
        "hint_quiet": (
            "Nobody is sharing this right now. It goes on by itself as soon as someone does.",
            "Op dit moment deelt niemand dit. Het gaat vanzelf verder zodra iemand dat doet.",
        ),
        "what_happened": ("What happened", "Wat er gebeurde"),
        "step_requested": ("Requested", "Aangevraagd"),
        "step_cancelled": ("Cancelled", "Geannuleerd"),
        "step_deleted": ("Deleted", "Verwijderd"),
        "step_switched": ("Another copy chosen", "Andere versie gekozen"),
        "step_found": ("Found", "Gevonden"),
        "step_waiting": ("Waiting to start", "Wacht om te beginnen"),
        "step_connecting": ("Connecting", "Verbinding maken"),
        "step_downloading": ("Downloading", "Downloaden"),
        "step_importing": ("Downloaded, going to Jellyfin", "Gedownload, gaat naar Jellyfin"),
        "step_problem": ("Problem", "Probleem"),
        "step_imported": ("In the library", "In de bibliotheek"),
        "step_failed": ("Download failed", "Download mislukt"),
        "step_gone": ("Download removed", "Download verwijderd"),
        "hint_almost": (
            "Downloaded. It will be in Jellyfin soon.",
            "Gedownload. Hij staat zo in Jellyfin.",
        ),
        "hint_approval": (
            "Cédric still has to approve this.",
            "Cédric moet dit nog goedkeuren.",
        ),
        "hint_ready": (
            "You can find it in Jellyfin, on your TV too.",
            "Je vindt hem in Jellyfin, ook op je tv.",
        ),
        "open_jellyfin": ("Open in Jellyfin", "Openen in Jellyfin"),
        "flag_available": ("Ready", "Klaar"),
        "flag_partial": ("Partly ready", "Deels klaar"),
        "flag_processing": ("On its way", "Onderweg"),
        "flag_pending": ("Requested", "Aangevraagd"),
        "uitkijk": ("Now at De Uitkijk", "Nu in De Uitkijk"),
        "see_all": ("See all", "Alles"),
        "uitkijk_lead": (
            "Films from De Uitkijk, the cinema in Amsterdam. The list is updated every day.",
            "Films uit De Uitkijk, het filmtheater in Amsterdam. De lijst wordt elke dag bijgewerkt.",
        ),
        "uitkijk_empty": ("The list is empty for now.", "De lijst is nu even leeg."),
        "uitkijk_unknown": ("Not recognised", "Niet herkend"),
        "uitkijk_unknown_hint": (
            "For these we are not sure which film it is. Tap one to search for it.",
            "Van deze weten we niet zeker welke film het is. Tik erop om te zoeken.",
        ),
        "new_in_jellyfin": ("New in Jellyfin", "Nieuw in Jellyfin"),
        "similar": ("More like this", "Lijkt hierop"),
        "with": ("With", "Met"),
        "trailer": ("Trailer on YouTube", "Trailer op YouTube"),
        "expected": ("Expected", "Verwacht"),
        "not_out": ("Not out yet", "Nog niet uit"),
        "request_early": ("Request in advance", "Alvast aanvragen"),
        "request_rest": ("Request the rest", "Vraag de rest aan"),
        "only_missing": ("Not in Jellyfin yet", "Nog niet in Jellyfin"),
        "more": ("Show more", "Meer laden"),
        "did_you_mean": (
            "Nothing found for that. Did you mean one of these?",
            "Daar is niets voor gevonden. Bedoelde je een van deze?",
        ),
        "back": ("Back", "Terug"),
        "scroll_left": ("Scroll back", "Schuif terug"),
        "scroll_right": ("Scroll on", "Schuif verder"),
        "genre_comedy": ("Comedy", "Komedie"),
        "genre_thriller": ("Thriller", "Thriller"),
        "genre_drama": ("Drama", "Drama"),
        "genre_family": ("Family", "Familie"),
        "genre_action": ("Action", "Actie"),
        "genre_crime": ("Crime", "Misdaad"),
        "genre_romance": ("Romance", "Romantiek"),
        "genre_documentary": ("Documentary", "Documentaire"),
        "lead": (
            "Search for a film or series, or pick one below. We add it to Jellyfin for you.",
            "Zoek een film of serie, of kies er hieronder een. Wij zetten hem voor je in Jellyfin.",
        ),
        "one_moment": ("One moment…", "Een ogenblik…"),
        "request_all_n": ("Request all # seasons", "Alle # seizoenen aanvragen"),
        "signed_in_as": ("Signed in as", "Ingelogd als"),
        "find_something": ("Find something to watch", "Zoek iets om te kijken"),
    }
)

_SOON = {
    "soon_home": ("You can watch it at home from {day}.", "Thuis te kijken vanaf {day}."),
    "soon_cinema": (
        "In cinemas from {day}. We add it once it can be watched at home.",
        "In de bioscoop vanaf {day}. We zetten hem klaar zodra hij thuis te kijken is.",
    ),
    "soon_in_cinema": (
        "Not out for watching at home yet. We add it as soon as it is.",
        "Nog niet thuis te kijken. We zetten hem klaar zodra dat kan.",
    ),
    "soon_series": ("Starts on {day}.", "Begint op {day}."),
}


def soon_text(soon: tuple[str, date | None], lang: str) -> str:
    key, day = soon
    text = _SOON[key][1 if lang == "nl" else 0]
    return text.format(day=date_text(day, lang) if day else "")


_UI.update(
    {
        "account": ("Account", "Account"),
        "administrator": ("Administrator", "Beheerder"),
        "language": ("Language", "Taal"),
        "switch_language": ("Language: English. Switch to Dutch", "Taal: Nederlands. Naar Engels"),
        "devices": ("Devices", "Apparaten"),
        "this_device": ("This device", "Dit apparaat"),
        "last_used": ("Last used", "Laatst gebruikt:"),
        "unknown_device": ("Unknown device", "Onbekend apparaat"),
        "ask_cancel": ("Cancel this request?", "Aanvraag annuleren?"),
        "ask_cancel_text": (
            "The download stops and it disappears from your list.",
            "Het downloaden stopt en hij verdwijnt uit je lijst.",
        ),
        "ask_cancel_series": (
            "Episodes that are already in Jellyfin stay there.",
            "Afleveringen die al in Jellyfin staan, blijven staan.",
        ),
        "yes_cancel": ("Yes, cancel", "Ja, annuleren"),
        "ask_remove": ("Remove from your list?", "Uit je lijst halen?"),
        "ask_remove_text": (
            "Only the request disappears. You can still watch it in Jellyfin.",
            "Alleen de aanvraag verdwijnt. Je kunt hem gewoon blijven kijken in Jellyfin.",
        ),
        "yes_remove": ("Yes, remove", "Ja, weghalen"),
        "ask_delete": ("Delete from Jellyfin?", "Verwijderen uit Jellyfin?"),
        "ask_delete_text": (
            "It disappears for everyone and its files are deleted. This cannot be undone.",
            "Hij verdwijnt voor iedereen en de bestanden worden verwijderd. "
            "Dit kun je niet ongedaan maken.",
        ),
        "yes_delete": ("Yes, delete", "Ja, verwijderen"),
        "no_keep": ("No, keep it", "Nee, laat staan"),
        "cancel_request": ("Cancel request", "Aanvraag annuleren"),
        "remove_from_list": ("Remove from list", "Uit lijst halen"),
        "delete_title": ("Delete from Jellyfin", "Verwijderen uit Jellyfin"),
        "done_cancelled": ("The request is cancelled.", "De aanvraag is geannuleerd."),
        "done_removed": ("Removed from your list.", "Uit je lijst gehaald."),
        "done_deleted": (
            "Deleted. It can take a few minutes before it is gone from Jellyfin.",
            "Verwijderd. Het kan een paar minuten duren voor hij uit Jellyfin weg is.",
        ),
        "remove_failed": (
            "That did not work completely. Try again in a minute.",
            "Dat is niet helemaal gelukt. Probeer het over een minuut opnieuw.",
        ),
        "delete_unknown": (
            "This title was added in another way, so it cannot be deleted from here.",
            "Deze titel is op een andere manier toegevoegd en kan hier niet verwijderd worden.",
        ),
    }
)

# The film helper (web/routes/helper.py).
_UI.update(
    {
        "helper_open": ("What to watch?", "Wat kijken?"),
        "helper_about": ("Ask about this", "Vraag hierover"),
        "helper_title": ("Film helper", "Filmhulp"),
        "helper_intro": (
            "Ask about films, series and your downloads. It can also look things up on the web.",
            "Vraag iets over films, series en je downloads. Hij kan ook dingen opzoeken op internet.",
        ),
        "helper_may_be_wrong": (
            "It can be wrong. It only adds something when you ask for that.",
            "Hij kan fouten maken. Hij voegt alleen iets toe als je dat vraagt.",
        ),
        "helper_about_title": ("You are asking about", "Je vraagt over"),
        "helper_box": ("Your question", "Je vraag"),
        "helper_send": ("Ask", "Vraag"),
        "helper_new": ("New conversation", "Nieuw gesprek"),
        "helper_close": ("Close", "Sluiten"),
        "helper_stop": ("Stop", "Stop"),
        "helper_stopped": ("Stopped", "Gestopt"),
        "helper_looked": ("What it looked at", "Waar hij naar keek"),
        "helper_sources": ("Sources", "Bronnen"),
        "helper_thinking": ("Thinking", "Denkt na"),
        "say_slow": ("Why is it not here yet?", "Waarom is hij er nog niet?"),
        "say_copy": ("Is there a better copy?", "Is er een betere versie?"),
        "say_similar": ("More like this", "Meer zoals dit"),
        "say_tonight": (
            "What shall we watch tonight? Look in the library, at what is already here.",
            "Wat zullen we vanavond kijken? Zoek in de bibliotheek, dus wat er al is.",
        ),
        "say_new": ("What is new and good?", "Wat is er nieuw en goed?"),
        "say_requests": ("How are my requests going?", "Hoe staat het met mijn aanvragen?"),
        "say_forgot": ("What is that film about", "Welke film gaat ook alweer over"),
        "chip_tonight": ("What shall we watch tonight?", "Wat zullen we vanavond kijken?"),
        "chip_forgot": ("I forgot a title", "Ik weet de titel niet meer"),
        "say_add": ("Add these to my requests", "Voeg deze toe aan mijn aanvragen"),
        "say_add_one": ("Add this one to my requests", "Voeg deze toe aan mijn aanvragen"),
        "helper_added": ("Added", "Toegevoegd"),
        "helper_undo": ("Undo", "Haal weg"),
        "helper_hello": ("What shall we watch?", "Wat gaan we kijken?"),
        "added_by_ai": ("Added by AI", "Toegevoegd door AI"),
        "helper_download": ("The download", "De download"),
        "helper_copies": ("Other copies", "Andere versies"),
        "helper_sharing": ("# people share it", "# mensen delen hem"),
        "helper_sharing_one": ("1 person shares it", "1 persoon deelt hem"),
        "helper_connected": ("connected to # of @ sharers", "verbonden met # van de @ delers"),
        "helper_switch": ("Take this copy", "Neem deze versie"),
        "helper_switch_hint": (
            "The new copy starts first, then the old download is removed. It starts again at 0%.",
            "Eerst begint de nieuwe versie, dan gaat de oude download weg. Hij begint weer bij 0%.",
        ),
        "helper_refused": (
            "Sign in again to use the film helper.",
            "Log opnieuw in om de filmhulp te gebruiken.",
        ),
        "helper_empty": ("Type a question first.", "Typ eerst een vraag."),
        "helper_busy": (
            "Still busy with your last question, or you asked a lot this hour. Try again later.",
            "Nog bezig met je vorige vraag, of je vroeg veel dit uur. Probeer het later opnieuw.",
        ),
        "helper_off": (
            "The film helper cannot be reached now. The rest of Scopeo works as usual.",
            "De filmhulp is nu niet bereikbaar. De rest van Scopeo werkt gewoon.",
        ),
        "helper_lost": (
            "The connection was lost. Ask again.",
            "De verbinding viel weg. Vraag het opnieuw.",
        ),
        "switch_copy_unknown": (
            "This copy is no longer on offer. Ask the film helper again.",
            "Deze versie is niet meer te kiezen. Vraag het de filmhulp opnieuw.",
        ),
        "switch_too_often": (
            "Another copy was tried twice today already. Nothing has changed.",
            "Er is vandaag al twee keer een andere versie geprobeerd. Er is niets veranderd.",
        ),
        "switch_changed_meanwhile": (
            "The download changed in the meantime. Nothing was switched, ask again.",
            "De download is intussen veranderd. Er is niets gewisseld, vraag het opnieuw.",
        ),
        "switch_already_here": (
            "The download is already finished. Nothing has changed.",
            "De download is al klaar. Er is niets veranderd.",
        ),
        "switch_same_copy": (
            "This is the same copy as the one that is downloading. Nothing has changed.",
            "Dit is dezelfde versie als die nu downloadt. Er is niets veranderd.",
        ),
        "switch_refused": (
            "This copy was not accepted. Nothing has changed.",
            "Deze versie werd niet aangenomen. Er is niets veranderd.",
        ),
        "switch_no_answer": (
            "No answer came, so it may or may not have worked. Look at the download before trying again.",
            "Er kwam geen antwoord, dus misschien is het wel gelukt. Kijk eerst bij de download.",
        ),
        "switch_failed": (
            "Switching did not work. Look at the download before trying again.",
            "Wisselen is niet gelukt. Kijk eerst bij de download voor je het opnieuw probeert.",
        ),
    }
)
