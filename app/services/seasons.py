"""Seasons of a series, pure functions (agent task file: D08-D11)."""


def parse_seasons(raw: list[str]) -> list[int] | None:
    """TODO (task D08). Season numbers from the checked boxes of a form (a list of strings).

    1. Not a list, an empty list, or more than 50 items -> None.
    2. Every item must be a str that, after stripping spaces, is 1 or 2 ASCII digits (0-9 only, check
       each character; not str.isdigit) with a value of at least 1. Any bad item -> None for the whole list.
    3. Return the numbers as a sorted list without duplicates.
    """
    if not isinstance(raw, list):
        return None
    if not raw or len(raw) > 50:
        return None
    result = []
    for item in raw:
        if not isinstance(item, str):
            return None
        s = item.strip()
        if len(s) not in (1, 2):
            return None
        if not all(c in "0123456789" for c in s):
            return None
        n = int(s)
        if n < 1:
            return None
        result.append(n)
    return sorted(set(result))


def season_text(seasons: list[int]) -> str:
    """Season numbers as plain English.

    1. Sort and remove duplicates first. An empty list -> "All seasons".
    2. Join runs of consecutive numbers: a run of one is "3", a longer run is "1-3" (first-last).
       Runs are joined by ", ".
    3. Prefix "Season " when there is exactly one season number, else "Seasons ".
       Examples: [2] -> "Season 2"; [1, 2, 3] -> "Seasons 1-3"; [1, 3, 5] -> "Seasons 1, 3, 5";
       [5, 4, 2, 1] -> "Seasons 1-2, 4-5".
    """
    if not seasons:
        return "All seasons"
    nums = sorted(set(seasons))
    runs: list[str] = []
    start = nums[0]
    end = nums[0]
    for n in nums[1:]:
        if n == end + 1:
            end = n
        else:
            if start == end:
                runs.append(str(start))
            else:
                runs.append(f"{start}-{end}")
            start = end = n
    if start == end:
        runs.append(str(start))
    else:
        runs.append(f"{start}-{end}")
    joined = ", ".join(runs)
    if len(nums) == 1:
        return f"Season {joined}"
    return f"Seasons {joined}"


def seasons_body(tmdb_id: int, seasons: list[int]) -> dict:
    """The JSON body for Seerr's `POST /api/v1/request` for a series with chosen seasons.

    {"mediaType": "tv", "mediaId": tmdb_id, "seasons": <sorted list without duplicates>}.
    An empty list gives "seasons": "all" (the string).
    """
    if not seasons:
        return {"mediaType": "tv", "mediaId": tmdb_id, "seasons": "all"}
    return {"mediaType": "tv", "mediaId": tmdb_id, "seasons": sorted(set(seasons))}


def available_seasons(raw: dict) -> list[int]:
    """The seasons worth offering, from Seerr's `/api/v1/tv/{id}` answer.

    1. raw.get("seasons") is a list (missing or None counts as empty) of dicts like
       {"seasonNumber": 1, "episodeCount": 10}. Skip items that are not dicts.
    2. Keep a season when seasonNumber is an int (not a bool) of at least 1 and episodeCount (default 0)
       is an int of at least 1. Season 0 (specials) and seasons without episodes are dropped.
    3. Return the numbers sorted, without duplicates.
    """
    seasons = raw.get("seasons")
    if not isinstance(seasons, list):
        return []
    result = set()
    for item in seasons:
        if not isinstance(item, dict):
            continue
        sn = item.get("seasonNumber")
        ec = item.get("episodeCount", 0)
        if isinstance(sn, bool) or not isinstance(sn, int):
            continue
        if isinstance(ec, bool) or not isinstance(ec, int):
            continue
        if sn < 1:
            continue
        if ec < 1:
            continue
        result.add(sn)
    return sorted(result)


def season_states(raw: dict) -> dict[int, str]:
    """What is already there or asked for, per season: "available", "partial" or "processing".
    Seasons that are not in the answer can be requested (Seerr refuses the others)."""
    media = raw.get("mediaInfo") or {}
    states = {}
    for request in media.get("requests") or []:
        if request.get("status") in (1, 2):
            for season in request.get("seasons") or []:
                states[season.get("seasonNumber")] = "processing"
    for season in media.get("seasons") or []:
        name = {2: "processing", 3: "processing", 4: "partial", 5: "available"}.get(
            season.get("status")
        )
        if name:
            states[season.get("seasonNumber")] = name
    return states
