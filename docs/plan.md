# Scopeo: invite-only request portal (plan)

Status: PLAN ONLY (written 2026-12-21 by the media session). Nothing is built or deployed.
Name: Scopeo (Greek *skopeo*, "to look"; not the container tool `skopeo`, mind the spelling when searching).
Owner: Cédric. A fresh session should be able to build v1 from this file alone. Read "Rules for the builder" first.

## Update 2026-12-21 (supersedes the poller design below)
**No poller, no Radarr/Sonarr keys.** Seerr already returns download progress per request
(`media.downloadStatus`: size, sizeLeft, status, timeLeft, for Radarr and Sonarr alike) to the logged-in user. So the
public pod talks to **Seerr only**, as the user, with that user's own Seerr session (stored encrypted per device). Seerr
itself verifies the Jellyfin password (`POST /api/v1/auth/jellyfin`), so Scopeo does not talk to Jellyfin either.
One deployment plus Postgres. Wherever the text below says "scopeo-poller", "Radarr queue" or "Jellyfin login", read
"Seerr's `downloadStatus`" and "Seerr login". Egress of the pod: Seerr :5055 and its Postgres only.

**Built (2026-12-22):** gate, single-use invites, revocable devices, login through Seerr, rate limits, audit log,
admin CLI (`invite-create|list|revoke`, `device-list|revoke`, `user-list|disable`, `stats`, `audit`), search with
movie/series and hide-available filters, season choice, requests page with one bar per request (series downloads
combined), English and Dutch, Dockerfile and CI. Agent loops A-D are done and merged; wiring was done by hand.
**Deploy notes:** only cloudflared may reach the pod (NetworkPolicy): rate limits trust `CF-Connecting-IP`.
**Left:** image release, manifests, secrets, tunnel hostname, first real login test.

**Update 2026-12-24 (0.11.0):** the poller is back, inside the one pod (`app/services/downloads.py`), with the Radarr and
Sonarr keys that were already there for cancelling. Seerr leaves out why a download has the status "warning", so a
torrent without connections looked like a broken one. It only reads the queue (and asks them to refresh it).
History: table `download_events`, 90 days; `python -m app.cli history [title]`, or "What happened" on a title page.

## How the agent builds (local agent loop)
Process from `local-ai-agent/docs/AGENT-LOOP.md`, tuned by the Dewdrop session:
- Claude writes ALL glue (routes, templates, models, migrations, wiring) and every security-sensitive part; the agent
  fills in small pure functions (1-3 per task, file and function names in the task title, `accept:` runs only that
  task's tests).
- Judge tests are written first and proven with a private reference solution kept OUT of the repo
  (`~/scopeo-reference/` on the Mac); then the stubs go in. 10-20 tasks per loop, one loop per phase, merge before the next.
- Step tests carry `@pytest.mark.task("A01")`; `tests/conftest.py` skips them while PLAN.md lists the task open, so
  `make check` stays green mid-loop. `make task K="a01"` runs one task's tests.
- Protected from the agent: tests, spec, security modules, models, migrations, templates, CSS, CI (`.agent-protected`).
- Queue a loop from the status page "Start an agent loop" (repo `cecedabro/scopeo`, branch `agent/scopeo-loop-a`).
  The devbox's GitHub token must include this repo (owner action in GitHub settings). The worker waits for CI.
- Review each run: REPORT.md, `TASKS=all make test`, read the diff, fix small things on the branch.
- Planned loops: A pure helpers (done: prepared), B Seerr client glue + pages (templates by Claude, query/format helpers
  by the agent), C polish/English texts, later TV, subtitles, AI assistant.

## 1. What and why
A small website that lets family (first: Cédric's dad) request movies and see how far they have downloaded.
- Search and request through **Seerr** (Seerr keeps doing approval, quotas, Radarr/Sonarr handoff).
- Show **download progress** for the user's own requests, taken from Radarr's (later Sonarr's) queue.
- **Invite-only:** the site is public on the internet but shows a "this page is private" screen to everyone who does not hold a device
  cookie. The only way to get a cookie is a single-use link that only Cédric (admin) can create.
- Same accounts as Jellyfin and Seerr (login checked against Jellyfin).
- Later: Bazarr subtitle button, TV, an AI assistant. Not in v1.

Why not just Seerr: Seerr has no download percentage and no invite-link gate. Why not Ruddarr/Radarr's UI: they
need keys with full rights and are not family friendly.

## 2. Decisions already made (do not re-litigate)
| Decision | Why |
|---|---|
| Progress comes from the Radarr/Sonarr **queue**, never from qBittorrent | qBittorrent has no read-only role; the queue is already matched to titles; the portal then holds no qBittorrent credentials |
| **Two pods:** a public `scopeo` web pod and an internal `scopeo-poller` | Radarr/Sonarr API keys have no read-only mode. Only the poller (no ingress) holds them; the public pod never does |
| The public pod acts as the **logged-in user** in Seerr (their own Seerr session), not with Seerr's admin key | A compromised portal then only has that user's rights (auto-approve and quota still apply per user) |
| Admin functions (create invite, add/remove users and devices) are **not served on the public hostname** | Invite creation is the crown jewel. It is a CLI in the pod and/or an admin page on an internal-only name (LAN/Tailscale) |
| One-time invite link, then a long-lived revocable device cookie, then a real login | Link leaks become useless after first use; cookie theft is fixable by revoking the device |
| Blank, identical response for everything without a valid cookie | Scanners and bots learn nothing; no timing or content differences |
| Code lives in this repo as a folder `scopeo/`, built on its own CI, deployed by Flux image automation | Cédric's choice |
| Borrow from Ruilingen (`~/ruilingen-portaal`, github `cecedabro/ruilingen-portaal`), do not rewrite | Same stack, same hosting, most hard parts exist and are tested (see section 4) |

## 3. Architecture
```
 phone ──HTTPS──> Cloudflare tunnel ──> scopeo (public pod, namespace scopeo)
                                           │ cookie? no -> blank page (same for every failure)
                                           │ yes + login -> pages
                                           ├──> Jellyfin  (verify login: AuthenticateByName)      [egress allow-list]
                                           ├──> Seerr     (as the user: search, request, own requests)
                                           └──> scopeo-poller (internal ClusterIP, read-only summary)
 scopeo-poller (no ingress) ──> Radarr /api/v3/queue, (Sonarr /api/v3/queue in phase 3)  [GET only, keys from OpenBao]
 Postgres (scopeo-db pod): users, invites, devices, login_failures, audit log
 Admin: `python -m app.cli invite ...` via kubectl exec, and/or internal-only admin page (home.cedricschippers.dev)
```
- **Poller output** (all the public pod ever sees): for each queue item `{tmdbId or tvdbId, title, percent, state, eta}`
  where percent = `100 * (1 - sizeleft/size)`, state in `queued | downloading | stalled | importing | failed`
  (from `status`, `trackedDownloadState`, `trackedDownloadStatus`). The poller polls every 5-10 s and serves
  `GET /progress` from memory on an internal port only. It never writes anything to Radarr/Sonarr.
- **Per-user view:** Seerr's request list (as the user) says which TMDB ids the user requested; show progress only for
  those. Admin sees all. After import the queue item disappears: then ask Seerr/Radarr "available" and show "Klaar".
- **Radarr identity:** queue items carry `movieId`; the poller maps it to `tmdbId` with `/api/v3/movie` (cache it).

## 4. What to borrow from Ruilingen (read these files in `~/ruilingen-portaal`)
Check the repo for the current state; copy and adapt, keep tests. Python 3.13, FastAPI, Jinja2, SQLAlchemy, Alembic,
Postgres 16, no JS framework.
| Need | Borrow | Adapt |
|---|---|---|
| App skeleton, layering, config | `app/main.py`, `app/config.py`, `app/db.py`, `app/web/responses.py`, `app/services/errors.py`, `CLAUDE.md` conventions (routes thin, rules in `services/`, `UserError`) | Rename, drop shift/listing code, English UI first (Dutch later is easy: strings in templates) |
| Security middleware: CSRF origin check, CSP, nosniff, `Referrer-Policy`, `no-store` | `guard` in `app/main.py`, `same_origin` in `app/web/session.py` | Keep strict CSP (no inline script/style) |
| Signed session cookie + `session_epoch` ("log out everywhere") | `app/web/session.py` | Add a **device** record: cookie holds a random device token, server stores only its hash; revocable per device. Keep the epoch for global logout |
| One-time links stored hashed, atomic burn, preview-safe button | `app/services/logins.py` (`make_link`, `consume_login`, `_use` uses `UPDATE ... WHERE used_at IS NULL`), the "opening the link only shows a button, the POST consumes it" flow | Becomes the **invite**: bound to one Scopeo user, expiry 48 h (configurable), put the token in the URL **fragment** (`/#...`) or require the button POST; GET on any path stays blank |
| Rate limit of failed attempts per IP in a table | `app/services/ratelimit.py` (`login_failures`) | Also count failed logins per username; lockout after ~5 for 15 min |
| Admin CLI | `app/cli.py` (`admin-link`, `join-link`) | `invite create <user> [--hours N]`, `invite list/revoke`, `device list/revoke`, `user add/disable`, `admin-link` bootstrap |
| Postgres layering, SERIALIZABLE `run_write`, advisory lock for migrations | `app/services/transaction.py`, `app/db.py`, `docker-entrypoint.sh` | Keep 2 replicas only if needed; 1 replica is fine for v1 (family use) |
| Container, probes, hardening | `Dockerfile` (UID 10001, read-only root fs, `/tmp` emptyDir, `/healthz`), `apps/ruilingen/prod/deployment.yaml` securityContext block | Same |
| CI and image pipeline | `.github/workflows/ci.yml`, `requirements.lock` + `uv pip compile` check, Flux ImageRepository/ImagePolicy/ImageUpdateAutomation (`apps/platform/flux/image-automation.yaml`) | See section 7 (build from a folder of this repo) |
| Theme/CSS approach and PWA icon | `app/static/style.css` tokens, manifest route | Optional later |

Do **not** copy: shift/listing/board code, planning mail, demo data, group-chat join link (Scopeo has no open join link).

## 5. Security requirements (acceptance checklist)
1. Any request without a valid device cookie returns the **same blank HTML page**, status 200 or 404 chosen once and
   used everywhere, same headers and body size, no redirect, no "login" hint. Includes `/login`, `/api/...`, unknown
   paths, and failed or expired invites. `/healthz` is the single exception and is internal (probe only, not routed
   publicly: make sure the tunnel ingress and Traefik do not expose it, or return the blank page unless the request
   comes from the kubelet/in-cluster).
2. Invite tokens: >= 256 bits random, only the hash stored, bound to one user, expire, **single use**, burned
   atomically (test with concurrent redemptions). Opening the link must not burn it (preview-safe). Token never in
   server logs, referrers or query strings (fragment or POST body).
3. After redemption the invite is dead; the device cookie is `HttpOnly; Secure; SameSite=Strict`, random, hashed in the
   DB, revocable, last-seen time stored. Login is still required (username + password verified against Jellyfin).
4. Login rate limit per IP **and** per username; constant-time-ish responses; never log passwords or tokens.
5. The public pod holds **no Radarr/Sonarr/Seerr admin key and no qBittorrent credentials**. Check `kubectl exec`
   env of the public pod.
6. NetworkPolicies (default deny): public pod ingress only from the cloudflared pods (and Traefik for the internal admin
   name); egress only to Jellyfin :8096, Seerr :5055, `scopeo-poller` and its own Postgres. Poller: no ingress except from
   the public pod, egress only to Radarr :7878 (and Sonarr :8989 in phase 3). Neither can reach qBittorrent or the NAS.
   Policy files for `media` and `ruilingen*` belong to other owners: the **owner's yes** is needed for rules in the `media`
   namespace (ingress from the new namespace to Radarr/Seerr/Jellyfin).
7. Poller only issues `GET` (enforced in code and covered by a test that fails on any other method).
8. CSP strict, no third-party scripts/fonts/analytics, no source maps. Secrets only from OpenBao via ExternalSecret,
   **nothing secret in git**, no keys in logs. Hand-made secrets are noted in the change log.
9. Admin surface is not routable from the internet (verify from outside: the admin path returns the blank page).
10. An audit log table (invite created/used/revoked, login success/fail, device revoked, request made) the admin can
    read in the CLI.

## 6. Features by phase
**Phase 0, groundwork (no cluster change):** repo folder `scopeo/`, FastAPI skeleton from Ruilingen, Postgres
models + Alembic migration, `docker compose` for local dev (own Postgres), tests, CI green.
**Phase 1, gate and login (v1a):** users, invites, devices, blank-page behaviour, login against Jellyfin, rate limits,
admin CLI, audit log. Tests for every item in section 5 that can be tested.
**Phase 2, search and request (v1b):** Seerr search (`/api/v1/search`), request movie (`POST /api/v1/request`), "my
requests" list with Seerr's status, honouring Seerr's quota/permissions errors with friendly messages.
**Phase 3, progress (v1c):** `scopeo-poller` + progress bar per own request; states and ETA; stalled hint ("waiting for
sources"). Then TV via Sonarr queue.
**Phase 4, polish:** theme, home-screen icon, English/Dutch strings, admin page on internal name, device list UI.
**Later:** Bazarr subtitle status/button, AI assistant (the local llama-server on the PC or the cluster GPU, tool calls
limited to the same safe actions, confirmation before requests), request notifications.

## 7. Repo, build and deploy
**Recommendation: its own repo `cecedabro/scopeo`** (like Ruilingen), manifests stay in this repo. Reasons: Flux commits to
this repo's `main` all day (CI path filters and rebases get noisy); a release/tag pipeline per app is already proven with
Ruilingen; sessions share this one checkout, so a separate repo lets the builder work in its own clone without colliding with
other sessions; the app has its own dependency lock, Renovate and branch protection. Downside: two repos to keep in sync.
Staying in this repo as `scopeo/` also works (below) if Cédric prefers; the builder must ask which one before starting.
If separate: the CI, Dockerfile and tests live in the new repo (copy Ruilingen's `ci.yml`), and only
`apps/projects/scopeo/` (manifests) and the Flux image automation entry live here.

- **Source (if it stays in this repo):** `scopeo/` at the root of this repo (own `README.md`, `Dockerfile`, `pyproject.toml`, `requirements.lock`,
  `app/`, `migrations/`, `tests/`). Keep it out of `apps/` (that folder is Flux-applied manifests only).
- **CI:** new workflow `.github/workflows/scopeo.yml` with `paths: ['scopeo/**']`: ruff, pytest against a Postgres service,
  alembic check, then build and push `ghcr.io/cecedabro/scopeo:<version-or-sha>` only on a tag `scopeo-vX.Y.Z` (releases)
  and, for a test copy if wanted, `dev-<ts>-<sha>` from a `dev` branch. Do not touch `.github/workflows/check.yml`.
  Flux commits to `main` all day: always `git pull --rebase` and push small.
- **Deploy manifests:** `apps/projects/scopeo/` (README from `apps/README-TEMPLATE.md`, namespace `scopeo` with restricted
  Pod Security, `scopeo` Deployment + Service, `scopeo-poller` Deployment + Service, `scopeo-db` Postgres StatefulSet like
  `apps/ruilingen/prod/postgres.yaml`, ExternalSecrets, NetworkPolicies, PDB optional), list the folder in
  `apps/kustomization.yaml`, run `scripts/check.sh`.
- **Image updates:** add ImageRepository/ImagePolicy/ImageUpdateAutomation entries in
  `apps/platform/flux/image-automation.yaml` (main-chat area: ask the owner), image line keeps the
  `# {"$imagepolicy": ...}` marker. Pin by version, never `latest`.
- **Secrets (OpenBao, created by the owner, never printed or committed):** `scopeo/app` (`SESSION_SECRET`,
  `DATABASE_URL` built from `scopeo/db`), `scopeo/poller` (`RADARR_API_KEY`, later `SONARR_API_KEY`).
  Seerr and Jellyfin need no admin key in the public pod (user logs in as themselves).
- **Public hostname:** needs a Cloudflare tunnel hostname (e.g. `scopeo.cedricschippers.dev` or a short domain) pointing at
  the `scopeo` Service; **no Cloudflare Access** (the invite gate replaces it). Ask the **main infrastructure chat** (networking,
  Cloudflare is the owner's dashboard). Suggest a Cloudflare rate-limit/WAF rule on the hostname and "bot fight" on.
- **Backups:** Postgres volume joins the normal Longhorn backup group (ask main chat). Data is small.

## 8. Who does what (areas)
- Media session (or its successor): the Scopeo code, poller, manifests under `apps/projects/scopeo/`.
- Main infrastructure chat: namespace/Flux image automation entries, Cloudflare tunnel hostname, OpenBao paths,
  NetworkPolicies that touch the `media` namespace (owner's yes), backups.
- Ruilingen peer: nothing, but read-only reference for patterns.
- Every change needs a row in `docs/changes/changes-YYYY-MM.md` with undo steps; every fixed bug an incident file.

## 9. Test plan (minimum)
- Unit/service tests: invite create/redeem/expire/revoke, atomic burn under concurrency, device revoke, rate limits,
  Jellyfin login success/fail (mock), blank-page equality across all failure kinds (byte-identical bodies),
  poller maps queue to the summary, poller refuses non-GET.
- Integration: local compose with a fake Seerr/Radarr/Jellyfin (small stub server) so the whole flow runs offline.
- Pre-go-live in the cluster: from outside, every path returns the blank page without a cookie; with a fresh invite the
  flow works once and the same link fails the second time; confirm `kubectl exec` env of the public pod holds no arr keys;
  `kubectl exec` network checks that the public pod cannot reach Radarr/qBittorrent directly.

## 10. Answers from Cédric (2026-12-21)
1. Hostname: `scopeo.cedricschippers.dev`.
2. Invite lifetime 48 h, device cookie 1 year rolling: accepted.
3. Admin: **CLI only for v1**. An internal-only admin page can come later if the risk stays low.
4. UI language: plain English.
5. Users: not created by hand and not open sign-up: an invite is bound to a Jellyfin username entered by the admin;
   the Scopeo user is created when that invite is redeemed.
6. Repo: see the recommendation in section 7 (separate repo `cecedabro/scopeo`), **waiting for Cédric's confirmation**.

## 11. Rules for the builder
- Follow `AGENTS.md` and `CLAUDE.md` in this repo: incident files, change log rows with undo steps, `git pull --rebase`
  before every push, touch only your files, never switch branches or reset, restart plain-manifest pods with
  `kubectl delete pod -l app=...`.
- Secrets never go to git, logs or chat. Do not ask for or print OpenBao unseal keys.
- Do not change anything in `apps/media/` (qBittorrent, Radarr, Seerr) or Cloudflare yourself: ask the owner or the main chat.
- Ask the owner before the first deploy and before exposing the hostname publicly.

## The film helper (built 2026-12-25, off until its settings are there)

The button with the ball at the bottom right (`_spark.html`; only the ball while you scroll down) grows into a panel (`static/helper.js`) where an administrator can ask about films, series and downloads.
The panel is outside `<main>`, so the conversation stays while pages change. The answers come from a separate service with its own
model (`assistant/scopeo` in `cecedabro/local-ai-agent`, whose README is the contract). Decided by the owner on 2026-12-25: administrators
only, for every request including those of others; the others maybe later, with limits.

- The browser only talks to Scopeo (`web/routes/helper.py`). The service gets a random conversation id, the language, the last six messages
  and the title the page is about. No names, cookies or keys.
- While it answers, and only then, the service may look things up on a second port (`app/internal.py`, `HELPER_PORT`, 8001). That app is not
  behind the public address and can change one thing: `add` puts a title in the requests of the person who asks, as that person.
- Scopeo draws everything itself. The model's words are plain text; posters are only of titles that Scopeo gave in that conversation, with
  Scopeo's own state; numbers come from the service's facts, not from the model.
- Adding films happens at once, without a tap, when the person asks for it in so many words (decided by the owner on 2026-12-26). The service
  checks the words; Scopeo only accepts a title it gave in that conversation, at most five for a question, and not after stop. A series needs
  a season, so without one the person picks it on a button. Each one gets an undo link and the label **Added by AI** in the requests
  (`services/helper_adds.py`: the number of the request is in the audit log, so there is no new table).
- Looking for films knows a genre, a language, years, films or series only, and the highest scores: `Wish` in `services/helper_films.py`.
- Anything else changes only after a tap. A request is the normal form, with that person's own Seerr rights. Another copy goes to the service's switch
  door, only for an administrator (here and in Seerr) and only a copy that was offered to that device in the last ten minutes.
- The service can search the web. Scopeo only shows pages with an https address and names their real host; a link opens in a new tab.
- **Stop** calls `/helper/stop`; leaving the site also ends the answer. The service then stops the model.
- The smooth text, the following scroll and the step lines come from Dewdrop and the homelab assistant (`cecedabro/local-ai-agent`). They are
  copies, because this is another repo: a fix there does not come here by itself.
- After a form the page loads again; the conversation is kept in `sessionStorage` of that tab for an hour and removed when signed out.
- Settings: `HELPER_ASK_URL`, `HELPER_ASK_KEY`, `HELPER_SWITCH_URL`, `HELPER_SWITCH_KEY`, `HELPER_LOOKUP_KEY` (keys of at least 32 characters).
  Without all of them there is no button and no second port.
