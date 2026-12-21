# Scopeo

Read `docs/plan.md` first: decisions, architecture, security checklist and phases are all there. Do not re-litigate the
decisions in section 2. Borrow patterns from https://github.com/cecedabro/ruilingen-portaal (FastAPI, Jinja2,
SQLAlchemy, Alembic, Postgres 16, one-time links, device sessions) instead of rewriting them.
Secrets never go into git, logs or chat. Deploy manifests are in cecedabro/homelab, not here; ask the owner before
the first deploy or before exposing the hostname.
