# Architecture

## Layers

```
CLI (typer) / scheduler container
        |
        v
pipeline.run_all -> pipeline.run_source (one session + one run row per source)
        |
        v
sources registry  --type-->  Scraper subclass  --yields-->  RawListing
        |                          |
        |                          +-- HttpClient   (rate limit, retries, no WAF retry)
        |                          +-- BrowserClient (headless Chromium, same throttle)
        |                          +-- Capabilities (server_side_price, max_pages, ...)
        v
filter + upsert (listing, price_history, triage default row)
        |
        v
Postgres  <--  sqladmin (/admin)
```

## Transports

- `HttpClient` — `httpx2` for APIs and server-rendered HTML. Retries 408/425/429/5xx with backoff,
  never retries WAF blocks, throttles per host with jitter.
- `BrowserClient` — one headless Chromium per source run, reused across pages. Same per-host
  throttle, `--no-sandbox`, `webdriver` flag removed, pt-BR locale. Used by the
  `zap_group_html`, `navent_html` and `olx_html` types, whose plain-HTTP responses are 403.
- A 403 mid-pagination is treated as **end of list** (`fetch_html` returns `None`), so the pages
  already collected are kept and the run is marked `partial` instead of failing.

## Key decisions

**Postgres is the source of truth.** Sheets/NocoDB/custom UI are views over the same data, so
switching the UI never touches the collector.

**Triage is a separate table.** `triage` holds `seen`, `interested`, `notes`. The scraper writes
only to `source`, `listing`, `price_history` and `run`. This makes it impossible for a collection
run to erase a user classification.

**Idempotent upsert.** `listing` is unique per `(source_id, external_id)`. A re-run updates
mutable fields, keeps `first_seen_at`, updates `last_seen_at` and appends `price_history` only
when the price actually changed.

**Deactivation, not deletion.** After a successful run, listings of that source that were not
seen are flagged `is_active = false`. A failed run never deactivates anything.

**Scraper types are strategies.** `src/imovel/sources/` is scanned at import time; each module
registers a class under a name. A `source` row selects the type and carries its JSON config,
validated with pydantic before the run starts. Unknown config keys are rejected so typos fail
loudly instead of silently producing empty runs.

**Capabilities drive the generic pipeline.** Price bands, early stop and pagination limits are
declared once per type, not per site.

## Price filtering

1. **Server-side** — ZAP/VivaReal (`precoMinimo`/`precoMaximo`), Imoview
   (`valorde`/`valorate`). Portals cap pagination at ~50 pages, so a price band is often the
   only way to cover the whole catalog.
2. **Ordering + early stop** — reserved for phase 2: the current sources return relevance or
   date order; there is no per-source early-stop flag yet.
3. **Local re-check** — always applied. Chaves na Mão silently ignores `precoMinimo`/
   `precoMaximo` (verified: five different URLs returned byte-identical pages), which is exactly
   why layer 3 cannot be optional.

## Web layer

```
/ (FastAPI)
├── /admin          sqladmin back office (audit, criteria, sources, runs)
├── /api/...        JSON API (session, listings, deck, triage, detail, backup, status, settings)
└── /novos ...      React SPA (TypeScript + Vite + MUI, built into web/dist at build time)
```

- `src/imovel/api/` holds the JSON routers; SQL and card view models stay in `web/queries.py`.
- The React app lives in `frontend/` and is built with `npm ci --ignore-scripts && npm run build`
  into `src/imovel/web/dist`. The bundle is not committed: the Docker image and CI build it in a
  Node stage before packaging the Python wheel; for local `imovel serve`/`pytest` runs, build it
  once first. The SPA uses pure MUI components (`@mui/material`, `@mui/icons-material`) with a
  custom MUI theme (`frontend/src/theme.ts`) inspired by the MUI docs: IBM Plex Sans, 12px radius,
  and light/dark color schemes via `ThemeProvider`/`CssBaseline`; avoid custom CSS files and keep
  styling in the theme/`sx`. FastAPI serves the SPA shell
  for the app routes, the hashed assets under `/assets`, and the shared `web/static` files under
  `/static`.
- Mutations are JSON requests guarded by the session CSRF token in the `X-CSRF-Token` header;
  unauthenticated API calls return `401` and the SPA redirects to `/login`. Login, setup, logout
  and the session bootstrap payload live under `/api/session`, `/api/login`, `/api/setup` and
  `/api/logout`.
- The only remaining server-rendered pages are `sqladmin` (and local OpenAPI docs).
- Authentication uses the single `admin_account` row (salted scrypt hash), created by the
  first-run `/setup` screen with a one-time token. By default the triage app requires an
  authenticated session; the admin can uncheck **Exigir login no app** in `/admin →
  Configurações` to open list/deck/detail and their APIs without login. `/admin`, backup,
  status, Telegram settings and logout still require the admin login in that mode. The session cookie (`__Host-session` on
  HTTPS, plain `session` on http://localhost; SessionMiddleware with the same secret and flags
  as sqladmin) is shared by both areas. The cookie has a 7-day absolute lifetime and a 12-hour
  idle timeout; a random epoch in `STATE_DIR` revokes every signed cookie on logout. sqladmin
  forms carry a double-submit token injected by a small script (the back office has no CSP,
  unlike the triage UI).
- Triage writes to `triage` (the only table the user owns) and appends to `triage_event`
  (undo + statistics). The scraper still never touches either.
- The offline queue keeps failed triage decisions in `localStorage` and replays them when the
  browser reconnects; deletes/notes are not queued.
- `/img` proxies listing photos: host allowlist (SSRF guard), per-CDN size rewriting, disk cache
  with negative caching and an LRU cap (`imaging.py`). This solves hotlink blocking, avoids
  handing the portals your IP, and means photos are downloaded only when viewed. Photos on a CDN
  outside the built-in list need `IMAGES_EXTRA_HOSTS`; relative listing/photo URLs are made
  absolute at ingestion (`imovel repair-urls` fixes rows stored before that).
- `/imovel/{id}` enriches on demand: one request per listing opened, cached in `listing_detail`
  for 7 days (`detail.py` extracts og:image, JSON-LD photos and description text).

## Dead listings and link validation

The listing page is the source of truth, not the source API. On the detail view the page is
fetched once (7-day cache for successes, 10-minute retry after a failure); `404`/`410` flips
`is_active` to false. `links.py` provides a bounded sweep (`check-links --limit N`) that rotates
through `link_checked_at`, skipping the browser-only portals, and the scheduler runs 30 per cycle.

Cards never link straight to the portal anymore: they open `/imovel/{id}`, which validates the
link and only then offers "Ver no site". A dead listing therefore cannot be reached by accident.
The deck also re-checks its top card, but only **after** the response is sent (a background task),
so a slow portal never blocks a swipe. Once that probe records a `404`/`410`, the stale card
disappears from subsequent deck results (the next load after the probe finishes); nothing is
removed from the response already rendered.

## Run accounting

Each execution writes a `run` row with `fetched`, `kept`, `created`, `updated`, `deactivated`,
`skipped_out_of_range`, `skipped_out_of_scope`, `skipped_other_city`, `skipped_invalid`,
`requests`, `failed_requests` and a status:

| Status | Meaning |
|---|---|
| `ok` | Listings kept, no failed requests |
| `partial` | Some requests failed but data was collected |
| `suspect` | Zero listings kept — likely broken selectors or a WAF block |
| `failed` | Exception before any conclusion; `error` holds the message |

`suspect` is the alarm for silent breakage: a `generic_html` source that starts returning zero
items instead of looking like "no new listings today".

`run`, `price_history` and `triage_event` are append-only and grow forever; `imovel prune`
keeps the newest 500 runs, 730 days of price history and 5,000 triage events by default.

## Schema evolution

Alembic owns the schema (`alembic.ini` + `migrations/`). The deploy stack runs a one-shot
`migrate` container (`alembic upgrade head`) before `app`, `scraper` and `notifier`. The app also
calls `db.ensure_schema()` on every start:

- database with `alembic_version` -> `alembic upgrade head`;
- fresh or legacy database -> `create_all` + `alembic stamp head`.

That combination means a brand-new install works without running Alembic by hand, while existing
installations pick up new revisions automatically. Tests still use `create_all` directly against
throwaway SQLite files.

- `/status` shows the latest run per source, image-cache counters and the last digest. A
  degraded source (failed, suspect, stale or never run) also renders a banner on `/novos` and
  `/deck`.
- `/configuracoes/telegram` stores the bot token encrypted with `SETTINGS_ENCRYPTION_KEY`,
  sends a test message and can disable delivery without deleting the token.
- Notes are edited on the detail page and stored in `triage.notes`; the card shows a small
  indicator. Bulk actions record a `batch_id` in `triage_event`, so one batch can be undone
  without touching listings decided later.
- `saved_filter` stores named query strings; `/novos` can apply one default filter.
- Manual dedupe corrections live in `listing.group_key_override`; all group queries use
  `coalesce(group_key_override, group_key)`.
- Card insights (new, price drop, stale, missing fields, below-neighborhood-median) are derived
  on read from `first_seen_at`, `last_seen_at`, `price_history` and active market data.

## Non-goals (phase 2)

Contact/visit/proposal CRM, multiuser auth, Web Push, on-demand scrape button, Leaflet map,
public lead-capture site, and a native app.
