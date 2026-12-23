"""Stopping and deleting titles in Radarr and Sonarr. Every step can be repeated: when something fails
halfway, trying again finishes the job."""

from app.clients.arr import ArrClient

DONE = {3, 5}  # Seerr request status: declined, completed


def season_numbers(request: dict) -> set[int]:
    return {s["seasonNumber"] for s in request.get("seasons") or [] if "seasonNumber" in s}


def still_wanted(requests: list[dict], mine: int) -> list[dict]:
    """The other open requests for the same title."""
    return [r for r in requests if r.get("id") != mine and r.get("status") not in DONE]


def stop_movie(radarr: ArrClient, tmdb_id: int) -> None:
    """Stop a film that is not finished. A film that has its file is left alone."""
    movie = radarr.find(tmdb_id)
    if movie is None or movie.get("hasFile"):
        return
    radarr.stop(radarr.downloads(movie["id"]))
    radarr.remove(movie["id"], files=False)


def stop_seasons(sonarr: ArrClient, tmdb_id: int, seasons: set[int]) -> None:
    """Stop what is unfinished of these seasons. Episodes that are there stay."""
    series = sonarr.find(tmdb_id)
    if series is None:
        return
    unfinished, files = set(), 0
    for s in series.get("seasons") or []:
        stats = s.get("statistics") or {}
        have = stats.get("episodeFileCount") or 0
        files += have
        if s["seasonNumber"] in seasons and have < (stats.get("totalEpisodeCount") or 1):
            unfinished.add(s["seasonNumber"])
    if not unfinished:
        return
    downloads = sonarr.downloads(series["id"])
    # One torrent can hold several seasons: keep it when one of those is still wanted.
    keep = {d.get("downloadId") for d in downloads if d.get("seasonNumber") not in unfinished}
    sonarr.stop([d for d in downloads if d.get("downloadId") not in keep])
    monitored = {s["seasonNumber"] for s in series["seasons"] if s.get("monitored")}
    if files == 0 and monitored <= unfinished:
        sonarr.remove(series["id"], files=False)
        return
    for s in series["seasons"]:
        if s["seasonNumber"] in unfinished:
            s["monitored"] = False
    sonarr.save(series)


def delete_title(arr: ArrClient, tmdb_id: int) -> bool:
    """Delete a title with its files. False when Radarr or Sonarr does not have it."""
    item = arr.find(tmdb_id)
    if item is None:
        return False
    arr.stop(arr.downloads(item["id"]))
    arr.remove(item["id"], files=True)
    return True
