# imovel-scrapper

Aggregates **for-sale** residential listings (houses and apartments) in **Rio Claro/SP** from
portals and local agencies into a single Postgres database, with a triage UI to validate the
collection.

Sprint 1 ships:

- three working sources — **Chaves na Mão** (portal), **Xavier Camargo** (local agency, Imoview)
  and **Pecini** (local agency, Kenlo);
- a **price window** (default BRL 100,000 – 600,000) applied server-side where possible and
  always re-checked locally;
- a **strategy registry** so new agencies are configuration and new platforms are one file;
- a `sqladmin` UI at `/admin` with filters, triage flags and per-run audit counters;
- a scheduled container that runs the collection every `SCRAPE_INTERVAL_SECONDS`.

## Quick start (local, sqlite)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

imovel seed          # tables + default criteria + starter sources
imovel scrape        # collect
imovel serve --host 127.0.0.1
# http://localhost:8000/setup — read the one-time token from data/setup_token.
# Or create/reset the admin directly: imovel admin reset --username admin
```

The first browser access shows the setup screen; after the administrator is created, `/login`
is the entry point. The session signing key and the setup token are generated in `data/`.
Build the frontend bundle once before starting the server locally (see [Frontend](#frontend)).

Without `DATABASE_URL` the default is `sqlite:///data/imovel.db`. If you already copied `.env`
for the containers, override it for local runs — environment variables win over `.env`:

```bash
DATABASE_URL=sqlite:///data/imovel.db imovel scrape
```

## Quick start (containers)

```bash
cp .env.example .env
docker compose up -d          # or: podman-compose up -d
docker compose exec app cat /app/data/setup_token
# open http://localhost:8080/setup and create the administrator
```

That starts `db` (Postgres), `app` (web UI on port 8000) and `scraper` (scheduled collector).
Database passwords are generated in the `imovel_secrets` volume on first start; no secrets go
in `.env`. The admin account is created at `/setup` and stored as a salted hash in Postgres.

## Triage interface

Mobile-first React SPA (TypeScript + Vite + MUI), served by the same FastAPI app on the same port and
backed by the JSON API under `/api`. It shares the admin credentials and the session cookie
(`__Host-session` under HTTPS), so one login covers both. The admin can uncheck **Exigir login no
app** in `/admin → Configurações` to leave the triage UI open while keeping `/admin`, backup,
status and Telegram settings password-protected.

| Route | Purpose |
|---|---|
| `/novos` | Listings you have not classified yet (20 per page, infinite scroll) |
| `/deck` | One card at a time; swipe or keyboard decisions post to the API and advance the deck |
| `/interessados` · `/talvez` · `/descartados` | Shortlists by decision |
| `/imovel/{id}` | Gallery, facts, price history, "also listed on", description |
| `/status` | Source health, image cache and digest status |
| `/configuracoes/telegram` | Configure, test and disable the Telegram bot |
| `/img?u=...&w=640` | On-demand image proxy (allowlisted hosts, disk cache) |

Filters (price range, neighborhood, bedrooms, R$/m² ceiling, type, source) are query-string
based, so any filtered view is a shareable URL. Triage buttons write to `triage` and append to
`triage_event`. A decision is only shown as saved after the API confirms it; failed decisions on
the list are queued in `localStorage` and replayed when the connection returns. The deck supports
swipe gestures, buttons and keyboard shortcuts (← no, → yes, Shift+↑ maybe). Keyboard/tap model:
**Enter opens the original ad in a new tab** (agency/portal page) and **tapping the card opens our
detail page**, which validates the link.

On `/novos`, **Ações em lote** applies approve/remove/maybe to every unseen listing matching the
current filters (neighborhood, type, price, source); a confirmation screen shows how many
listings will change before applying.

The detail page fetches the listing page **once** on demand (7-day TTL, cached in
`listing_detail`) — no bulk image download, no iframe (portals send `X-Frame-Options: DENY`).

### Frontend

Frontend source lives in `frontend/`. The generated bundle under `src/imovel/web/dist` is not
versioned: the Docker image and CI build it with Node before packaging the Python wheel. The SPA
uses pure MUI components (`@mui/material` and `@mui/icons-material`) with a custom MUI theme
inspired by the MUI docs (IBM Plex Sans, 12px radius, light/dark color schemes via CSS variables);
keep styling in the theme/`sx` and avoid custom CSS files. For local development, build it before
`imovel serve`, `make dev`, `make e2e` or `pytest`:

```bash
cd frontend
npm ci --ignore-scripts
npm run lint
npm run build
```

For UI development with hot reload, run `npm run dev` in `frontend/` alongside `imovel serve`
on port 8000; Vite proxies the API and images to the backend.

## Agent skills

The repository ships its own predefined [Agent Skills](https://agentskills.io/) in
`.agents/skills/`, so coding agents have project-specific guidance available on demand without
extra setup:

- `imovel-add-source` — sources, probe, scrapers, fixtures and parsing tests.
- `imovel-schema-backup` — models, Alembic migrations, seed and backup/restore.
- `imovel-frontend` — React/Vite/MUI UI, API/CSRF/offline behavior and frontend build.

Generic official/third-party skills are not versioned here; see
[`.agents/skills/README.md`](.agents/skills/README.md) for recommended sources and install notes.
Discovery is cross-harness: OpenCode, Gemini CLI, Codex and other compatible agents read
`.agents/skills/`; OMP follows `.omp/rules/agent-skills.md`; Claude Code uses the `CLAUDE.md`
entrypoint and `.claude/skills` alias.

## Dead listings

Agencies on Imoview keep returning properties in their API after they remove the page (sampled:
10 of 10 old Xavier Camargo listings answered `410 Gone`). Two layers keep that out of your way:

- opening a listing fetches its page once; `404`/`410` deactivates it and the card stops
  appearing (a cached failure is retried after 10 minutes, not a week);
- `imovel check-links --limit N` validates a rotating sample of plain-HTTP sources and
  deactivates the dead ones. The scheduler runs it with `--limit 30` after each collection.

Browser-only portals are skipped by the sweep (they answer 403 to plain HTTP).

## CLI

| Command | What it does |
|---|---|
| `imovel seed` | Creates tables, default criteria and starter sources. Idempotent, never overwrites your edits. |
| `imovel scrape [-s SOURCE] [--min-price N] [--max-price N]` | Runs enabled sources and prints per-source counters. |
| `imovel sources` | Lists configured sources with their last run. |
| `imovel types` | Lists registered scraper types and capabilities. |
| `imovel probe URL` | Fingerprints a site and suggests the scraper type + config. |
| `imovel stats` | Quick counters over the database. |
| `imovel version` / `imovel --version` | Prints the application version. |
| `imovel repair-urls [--dry-run]` | Makes stored listing/photo URLs absolute using each source host. |
| `imovel digest [--dry-run]` | Builds/sends the Telegram digest (daily by the notifier). |
| `imovel doctor` | Prints the health verdict for every configured source. |
| `imovel check-images [--limit N]` | Probes a sample of stored photos through the image proxy. |
| `imovel prune [--runs N] [--history-days N] [--events N]` | Drops old runs, price history and triage events so the database stays bounded. |
| `imovel serve` | Starts the web UI (`/admin`) + `/healthz` + `/readyz` + `/version` + `/status`. |

## Search criteria

Stored in the `criteria` table (a single row) and editable in `/admin`. Precedence:

```
CLI flags (--min-price/--max-price)  >  criteria row  >  env defaults  >  100000 / 600000
```

Price filtering happens in three layers: server-side parameters when the source supports them,
a mandatory local re-check before persisting, and a conservative page/item budget. Items dropped
by the local check are counted as `skipped_out_of_range` in the `run` table — a high number there
means the source ignored the filter.

## Data model

| Table | Contents |
|---|---|
| `source` | Site id, name, scraper `type`, JSON `config`, `enabled` |
| `listing` | Normalized listing, unique per `(source_id, external_id)` |
| `price_history` | One row per price observation (only when the price changes) |
| `triage` | **Your** flags: `seen`, `interested`, `notes` — the scraper never writes here |
| `run` | Audit row per source execution with counters and status |
| `criteria` | Editable search criteria (price window, types, neighborhoods, limits) |
| `saved_filter` | Named filter strings and the optional default for `/novos` |
| `digest_run` | Audit/idempotency row for each Telegram digest |
| `notification_settings` | Telegram bot config (token encrypted at rest) |

Manual dedupe corrections live in `listing.group_key_override`; the scraper never touches it.

Listings that disappear from a successful run become `is_active = false`; nothing is deleted.

Areas: `area_usable` is the built/private area, `area_land` is the lot size, `area_total` is
kept for sources that expose a single undifferentiated "total area".

## Sources

| Source | Type | Land area | Notes |
|---|---|---|---|
| Chaves na Mão | `json_ld` | no | Portal listing pages expose only one area (`floorSize`). |
| Xavier Camargo | `imoview_api` | yes | Imoview API returns built area (`areaprincipal`) and lot (`arealote`). |
| Pecini | `kenlo_api` | no | Kenlo API exposes built area only; lot size only when written in the description. |
| VivaReal | `zap_group_html` | no | Needs Chromium; 30 per page, `?pagina=N`. |
| ZAP Imóveis | `zap_group_html` | no | Same OLX Group markup as VivaReal. |
| OLX Imóveis | `olx_html` | no | Own markup; 50 per page, `?o=N`. |
| Imovelweb | `navent_html` | no | Cloudflare; needs a fresh browser context per page. |

Browser-driven sources need Chromium (`playwright install chromium`, already in the image). They
are slower by design: each page is a real navigation plus the 3s per-host interval.

Known limitation: VivaReal, ZAP, OLX and Imovelweb block plain HTTP (403 / WAF) and need a
browser driver — that is phase 2, together with cross-site deduplication and a map view.

## Adding a source

See [docs/adding-a-source.md](docs/adding-a-source.md). Short version:

```bash
imovel probe https://www.some-agency.com.br/venda
# review the suggested config in /admin -> Source -> create / edit
```

Adding an agency on a known platform is a `source` row. Adding a platform is one module with
`@register("type_name")` in `src/imovel/sources/`.

## Backups

The backup is part of the web UI: `/backup` (link **backup** in the top bar).

- **Baixar backup agora** creates a `pg_dump` custom-format archive and downloads it to the
  client computer. The file contains the listings, the triage and the price history.
- **Restaurar** uploads a `.dump`, asks for the admin password and the word `RESTAURAR`, writes a
  safety dump of the current state and replaces the data in a single transaction.
- Only one dump/restore runs at a time; normal pages answer 503 while a restore is running and
  the scraper skips its cycles through the maintenance flag.

The old CLI dump script is kept for emergencies:

```bash
make backup                            # dump -> ./backups/imovel-YYYYmmdd-HHMMSS.dump
make backups                           # list, newest first
make restore FILE=imovel-2026...dump   # restore (takes a safety dump first)
```

Details and the migration runbook: [docs/backup-restore.md](docs/backup-restore.md).
Production deployment on Dockhand/Traefik/TinyAuth: [docs/deploy-dockhand.md](docs/deploy-dockhand.md).

## Schema migrations

Alembic owns the schema. The deploy stack runs a one-shot `migrate` container
(`alembic upgrade head`) before `app`, `scraper` and `notifier`; the app also calls
`ensure_schema()` on startup, which:

- upgrades a versioned database (`alembic_version` present) to `head`;
- creates the current schema and stamps it for a fresh or legacy database.

Manual commands (same behaviour, explicit):

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe the change"
```

`alembic.ini`/`migrations/` live in the repo and in the image, so a new revision deploys with
the next build — no manual `ALTER TABLE`.

## Development

```bash
make test           # offline contract tests (network tests are marked `live`)
make lint           # ruff
make build          # rebuild the image
make up / make down # compose stack
make refresh        # recreate containers on the new image, then prune the old one
make clean          # drop dangling images + build cache
```

**Browser tests never touch your data.** `make e2e` creates a throwaway database
(`imovel_e2e`), seeds six fake listings and serves it on port 8081; the script refuses to run if
the database name is not the sandbox one. Use it for any Playwright check of swipe/triage.

**Disk hygiene:** every rebuild leaves the previous image behind (~1.8 GB each). Run `make clean`
after building; it only prunes *images and build cache*. Collected data is never touched — it
lives in the Postgres volume (`data/pgdata`) and in the database itself.

Architecture and design decisions: [docs/architecture.md](docs/architecture.md).
Per-source technical notes (endpoints, selectors, quirks): [docs/selectors.md](docs/selectors.md).

## Portability

The image is stateless; only `./data/pgdata` persists (the Dockhand stack uses the named volume
`imovel_pgdata`). All configuration is environment driven. For a production host, follow
[docs/deploy-dockhand.md](docs/deploy-dockhand.md); it uses `deploy.compose.yaml` with Traefik
labels and no published ports. Works with `docker` and `podman` (rootless) alike.

The image ships Chromium and its shared libraries (~1.3 GB) because four sources need a real
browser. On a memory-constrained host, budget ~1 GB of RAM: one browser instance runs at a time,
inside the `scraper` container.
