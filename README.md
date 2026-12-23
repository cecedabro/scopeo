# Scopeo

An invite-only website where family can request movies (through Seerr) and watch how far the download has come
(Seerr reports it per request). Public on the internet, but everyone without a device cookie sees one identical
"this page is private" screen. The only way in is a single-use invite link that only the admin can create (a command run in the pod).
After that you still log in with your Jellyfin account (checked by Seerr).

Status: the app is complete (invites, login, Discover, search with filters, title pages with season choice,
request progress, English and Dutch, admin commands). Reading has been tested against the real Seerr; the
login and a real request have not. Not deployed yet. All styling is in `app/static/style.css` (tokens in
`:root`). Plan, decisions and the build process: [docs/plan.md](docs/plan.md).

## Choosing a quality
The title page offers a quality when Radarr and Sonarr have profiles named exactly `2160p or lower`,
`1080p or lower`, `720p or lower` or `480p or lower` (at least two), and Seerr's default profile is one of them.
That default is what a request uses when nothing is chosen. Without them the choice is not shown.

## Develop
```bash
uv venv --python 3.12 && uv pip install -e '.[dev]'
make check                      # lint + tests that should pass now (tests start a throwaway Postgres)
TASKS=all make test             # every test, including step tests of unfinished agent tasks
.venv/bin/python -m app.cli --help
```

Part of a self-hosted homelab (https://github.com/cecedabro/homelab). Deploy manifests live there in
`apps/projects/scopeo/`; this repo holds the code, CI and the container image build.
