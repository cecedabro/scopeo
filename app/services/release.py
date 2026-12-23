"""When a title can be watched at home, pure functions. Radarr only starts once a digital or disc release
is out, so a film that is still in the cinema needs another text than "a few minutes"."""

from datetime import date

CINEMA_DAYS = (
    120  # after this long without a known home release, assume it is simply missing at TMDB
)
_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "nl": "januari februari maart april mei juni juli augustus september oktober november december",
}


def parse_date(raw: object) -> date | None:
    try:
        return date.fromisoformat(raw[:10]) if isinstance(raw, str) else None
    except ValueError:
        return None


def home_dates(raw: dict) -> list[date]:
    """Digital (4) and disc (5) release dates from Seerr's movie answer: Dutch and American ones when
    there are any, else those of every country."""
    near, all_dates = [], []
    for country in (raw.get("releases") or {}).get("results") or []:
        for item in country.get("release_dates") or []:
            day = parse_date(item.get("release_date"))
            if item.get("type") in (4, 5) and day:
                all_dates.append(day)
                if country.get("iso_3166_1") in ("NL", "US"):
                    near.append(day)
    return sorted(near or all_dates)


def soon(raw: dict, media_type: str, today: date) -> tuple[str, date | None] | None:
    """(text key, date) for a title that cannot be watched at home yet, else None."""
    if media_type == "tv":
        first = parse_date(raw.get("firstAirDate"))
        return ("soon_series", first) if first and first > today else None
    home = home_dates(raw)
    if home:
        return ("soon_home", home[0]) if home[0] > today else None
    cinema = parse_date(raw.get("releaseDate"))
    if cinema is None:
        return None
    if cinema > today:
        return ("soon_cinema", cinema)
    return ("soon_in_cinema", None) if (today - cinema).days < CINEMA_DAYS else None


def date_text(day: date, lang: str) -> str:
    return f"{day.day} {_MONTHS['nl' if lang == 'nl' else 'en'].split()[day.month - 1]} {day.year}"
