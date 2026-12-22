# Scopeo

An invite-only website where family can request movies (through Seerr) and watch how far the download has come
(Seerr reports it per request). Public on the internet, but everyone without a device cookie sees one identical
blank page. The only way in is a single-use invite link that only the admin can create (a command run in the pod).
After that you still log in with your Jellyfin account (checked by Seerr).

Status: the app is complete and tested locally (invites, login, search with filters, season choice,
request progress, English and Dutch, admin commands). Not deployed yet. Not yet tried against the real
Seerr login. Plan, decisions and the build process: [docs/plan.md](docs/plan.md).

## Develop
```bash
uv venv --python 3.12 && uv pip install -e '.[dev]'
make check                      # lint + tests that should pass now (tests start a throwaway Postgres)
TASKS=all make test             # every test, including step tests of unfinished agent tasks
.venv/bin/python -m app.cli --help
```

Part of a self-hosted homelab (https://github.com/cecedabro/homelab). Deploy manifests live there in
`apps/projects/scopeo/`; this repo holds the code, CI and the container image build.
