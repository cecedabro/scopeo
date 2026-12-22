# Scopeo spec for the agent loops

Scopeo is an invite-only website where family request movies and watch their download progress.
It talks to Seerr only, as the logged-in user. Everything here is read-only knowledge for the agent:
the exact behaviour of each task is in its function docstring and in `tests/judge/`.

## 1. Loop A: pure helpers (tasks A01-A10)
No network, no database, no HTTP. Plain functions that turn Seerr's JSON into the data shapes in
`app/clients/types.py` and into short English texts.

## 2. Seerr JSON shapes (real samples, trimmed)
Search, `GET /api/v1/search?query=dune` -> `{"page": 1, "totalResults": 20, "results": [ ... ]}` where a movie is
`{"id": 1170608, "mediaType": "movie", "title": "Dune: Part Three", "releaseDate": "2026-12-15",
"overview": "...", "posterPath": "/d43f....jpg", "mediaInfo": {"status": 5}}` (`mediaInfo` only when Seerr
knows the title), a series uses `name` and `firstAirDate`, people have `mediaType: "person"`.

Requests, `GET /api/v1/request?take=30&sort=added` -> `{"pageInfo": {...}, "results": [ ... ]}` where one is
`{"id": 36, "status": 2, "type": "movie", "media": {"tmdbId": 278927, "status": 3, "downloadStatus": [
{"externalId": 121, "size": 8709331129, "sizeLeft": 6498271232, "status": "downloading",
"timeLeft": "02:31:54", "estimatedCompletionTime": "2026-12-21T20:39:54.000Z", "title": "..."}]}}`.
Request status: 1 waiting for approval, 2 approved, 3 declined. Media status: 1 unknown, 2 pending,
3 processing, 4 partly available, 5 available. `downloadStatus` is an empty list or missing when nothing
is downloading. Download `status` values seen: downloading, completed, paused, queued, delay, failed,
warning, downloadClientUnavailable.

## 3. Loop B: helpers for the pages (tasks B01-B10)
Same style as loop A: pure functions in `app/services/inputs.py`, `app/services/present.py` and `parse_title` in
`app/clients/seerr_parse.py`. The pages (`app/web/routes/media.py`, templates) already call them. Titles: Seerr
`/api/v1/movie/{id}` has `title`, `/api/v1/tv/{id}` has `name`.

## 4. Loop C: series totals and admin text (tasks C01-C07)
Pure helpers in `app/services/series.py` (several downloads of one request folded into one) and
`app/services/cliformat.py` (text for the admin command line). The human wires them in after the loop.

## 5. Loop D: Dutch texts, seasons, filters, invite stats (tasks D01-D16)
Pure helpers in `app/services/texts.py` (English and Dutch page texts), `seasons.py` (series seasons),
`filters.py` (search filters and one admin statistics line). The human wires them into the pages after the loop.
The English texts are exactly what `labels.py`, `present.py` and `progress.py` already produce.

## 6. After the loops
Wiring the helpers into the pages and the admin commands is done by hand (no agent tasks open).
