# Deploy on Dockhand behind Traefik and TinyAuth

The production stack is `deploy.compose.yaml`. The release workflow publishes two targets:
`web-<tag>` (no Chromium; app, migrate and notifier) and `scraper-<tag>` (Playwright/Chromium).
Dockhand pulls prebuilt images and runs five
containers: `db` (Postgres 16), `migrate` (one-shot Alembic upgrade), `app` (web UI + backup
page), `scraper` (scheduled collector) and `notifier` (Telegram digest). The database is never
published on the host; only Traefik reaches the app.

## Prerequisites

- Docker Engine and Dockhand on the target host.
- An external Traefik instance with a Docker network (default name `traefik`) and a certificate
  resolver (default name `letsencrypt`).
- A TinyAuth forward-auth middleware reachable by Traefik (default reference `tinyauth@file`).
- A DNS record for the chosen domain pointing at the Traefik entrypoint.
- The Git repository reachable by Dockhand (the repository is public today).

## Create the stack in Dockhand

**Stacks → New stack → Git**:

| Field | Value |
|---|---|
| Repository | `https://github.com/brunoanhaia/imobi-scrapper.git` |
| Branch | `main` |
| Compose file path | `deploy.compose.yaml` |
| Context directory | `.` (repository root) |
| Build images on deploy | **on** |
| Auto-sync | optional (schedule or webhook) |

### Secrets

There are **no database or admin passwords** in the Compose environment. On the first start,
the `db` entrypoint generates `postgres_password` and `app_db_password` with owner-only
permissions in the `imovel_secrets` volume, applies them to the fixed `imovel`/`imovel_app`
roles, and only then publishes the readiness marker used by the app.

- The app, scraper and backup service read `app_db_password` from the shared volume.
- The admin account is created at `/setup` and stored as a salted hash in the `admin_account`
  table (so it is included in database backups).
- The session signing key and the one-time setup token are generated in the `imovel_state`
  volume; read the token with `docker compose exec app cat /app/data/setup_token` on first
  start (it is never written to the logs).
- If the `imovel_secrets` volume is lost, the next start generates new passwords and rotates
  the roles through the local Postgres socket. No manual SQL is required.

### Non-secret environment

Copy `deploy/.env.example` and adjust:

- `POSTGRES_USER`, `POSTGRES_DB`;
- `APP_DOMAIN` (hostname only, e.g. `imoveis.example.com`);
- Traefik/TinyAuth middleware and network settings;
- criteria, scrape interval and backup limits.

The Traefik labels are already in `deploy.compose.yaml`:

```yaml
traefik.enable: "true"
traefik.docker.network: traefik
traefik.http.routers.imovel.rule: Host(`imoveis.example.com`)
traefik.http.routers.imovel.entrypoints: websecure
traefik.http.routers.imovel.tls.certresolver: letsencrypt
traefik.http.routers.imovel.middlewares: tinyauth@file
traefik.http.services.imovel.loadbalancer.server.port: "8000"
```

If your TinyAuth middleware is defined with another name, change `TINYAUTH_MIDDLEWARE` (for
example `tinyauth@docker`). A file-provider middleware looks like:

```yaml
http:
  middlewares:
    tinyauth:
      forwardAuth:
        address: http://tinyauth:3000/api/auth
        trustForwardHeader: true
        authResponseHeaders: ["Remote-User", "Remote-Groups", "Remote-Email", "Remote-Name"]
```

## First deploy

1. Deploy the stack. `db` generates the database secrets and rotates the roles, `migrate`
   runs `alembic upgrade head` and exits, then `app` starts in setup mode; `scraper` seeds the
   criteria/sources.
2. Read the one-time setup token from the state volume:

   ```bash
   docker compose exec app cat /app/data/setup_token
   ```

   The app stays in setup mode until the administrator is created.
3. Open `https://<APP_DOMAIN>/setup` (through TinyAuth), enter the token and choose the admin
   username/password.
4. Log in with the new credentials at `/login`.
5. Optionally open `/admin → Configurações` and uncheck **Exigir login no app** when TinyAuth
   already protects the triage UI. The back office, backup, status and Telegram settings still
   require the admin login.
6. Check `/novos` and `/deck`, then `/backup` (see [backup-restore.md](backup-restore.md)).
7. Optionally enable Dockhand auto-sync so a push to `main` rebuilds and redeploys the stack.

## Update / rollback

- **Update**: push to `main`, then Dockhand *Deploy* (or let auto-sync run). The image is rebuilt
  and the stack redeployed; the named volumes keep the data.
- **After restoring egress** (for example after fixing a network change): clear the stale negative
  cache so failed photos are retried:
  `docker exec imovel-app sh -c 'rm -f /app/data/img-cache/*.miss'`. Placeholder responses are not
  cached by the browser; if an older tab still holds a cached placeholder, a hard refresh clears it.
- **Rollback**: deploy an earlier commit from the same Git stack (Dockhand keeps the deploy
  history); if a migration ran, restore a backup downloaded before the update.

## Volumes

| Volume | Contents | Backup |
|---|---|---|
| `imovel_pgdata` | Postgres data | use `/backup` (dump download) |
| `imovel_state` | image cache, maintenance flag, safety dumps | not required |

## Telegram digest

- Open `/configuracoes/telegram`, paste the `@BotFather` token, the chat id and save.
- Put `SETTINGS_ENCRYPTION_KEY` (32-byte urlsafe base64 Fernet key) in Dockhand Secrets before
  saving a token in the UI. Without it, use `TELEGRAM_BOT_TOKEN` in the environment instead.
  Generate one with:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `DIGEST_ENABLED=false` is a hard kill switch. The screen can also disable delivery while
  keeping the saved token.
- The `notifier` service runs `imovel digest` every `NOTIFIER_INTERVAL_SECONDS` (default 300 s)
  and records each attempt in `digest_run`.

## Network and security notes

- `app` and `db` publish **no** host ports. The only entry point is Traefik, gated by TinyAuth.
- `notifier` joins `imovel_db` and `imovel_egress`; it only talks to the database and Telegram.
- `migrate` joins only `imovel_db`, runs once and exits. It connects as the application role,
  which owns the database and the `public` schema (`scripts/db-rotate.sql`), so the tables it
  creates remain usable by the runtime containers. If it fails, `app`, `scraper` and `notifier`
  do not start, so a broken migration cannot leave a half-deployed stack serving traffic.
- `notifier` receives the same environment mapping as `app` (database, encryption key, Telegram
  and digest settings).
- `app` joins three networks: `imovel_db` (internal, database only), `imovel_egress` (outbound,
  for the on-demand image proxy and the deck link validation) and `traefik` (ingress). Without
  `imovel_egress` the app cannot download photos that are not already cached, so those cards
  fall back to the placeholder; cached photos still render because the proxy checks its disk
  cache first.
- `SESSION_HTTPS_ONLY=true` marks the session cookie `Secure` and switches its name to
  `__Host-session` (so sibling subdomains cannot set it); `ALLOWED_HOSTS` is the public hostname.
- Sessions expire after 7 days or 12 hours without activity, and logout rotates the shared
  epoch in `STATE_DIR`, revoking every signed cookie. `SESSION_IDLE_SECONDS` adjusts the idle
  window.
- `FORWARDED_ALLOW_IPS` defaults to loopback. Set it to the Traefik network CIDR (for example
  `FORWARDED_ALLOW_IPS=172.20.0.0/16`) to accept `X-Forwarded-For` from that network.
  Any container in that CIDR can influence per-IP login buckets. The throttle also keeps a
  per-username bucket, so rotating the header does not remove the account lockout.
- The app always accepts the `localhost`/`127.0.0.1` Host headers so the container healthcheck
  works; `ALLOWED_HOSTS` still restricts the public domain.
- Database and session secrets are generated in the containers; never commit a real `.env`.
- Chromium tries its sandbox first. If the host kernel blocks unprivileged user namespaces,
  the scraper logs a warning and retries with `--no-sandbox`; set `BROWSER_NO_SANDBOX=true`
  to skip the attempt (the container still runs non-root with all capabilities dropped).

## Least-privilege database role and secrets

The bootstrap superuser (`POSTGRES_USER`, default `imovel`) is only used locally by the `db`
entrypoint. The application, scraper and backup service connect as the fixed `imovel_app`
role, which owns the database and schema and is granted `pg_signal_backend`.

On every start, `scripts/db-entrypoint.sh`:

1. generates `postgres_password` and `app_db_password` in the `imovel_secrets` volume when
   they are missing;
2. starts the official Postgres entrypoint;
3. applies both passwords through the local socket, creates `imovel_app` if needed, grants
   `pg_signal_backend`, and transfers existing tables/sequences/views owned by the bootstrap
   role to the app role;
4. writes `/run/secrets/db_ready`, which the `db` healthcheck requires before the app starts.

This also works on an existing `imovel_pgdata` volume: the rotation uses the local socket, so
the old bootstrap password is not needed. No `APP_DB_*` variables are required.

The `db` service mounts `./scripts/db-entrypoint.sh` and `./scripts/db-rotate.sql`; deploy from
a repository checkout (or keep both files next to `deploy.compose.yaml`).

To inspect the database manually:

```bash
docker compose exec db psql -U imovel -d imovel
```

The local socket uses trust authentication inside the official image. If the `imovel_secrets`
volume is lost, restart the stack; the entrypoint regenerates the passwords and rotates the
roles automatically.

### Administrator recovery

The admin account lives in the `admin_account` table as a salted hash. If the password is lost,
run the recovery command inside the app container:

```bash
docker compose exec app imovel admin reset --username admin
```

The command updates or creates the account, removes a pending setup token and rotates the
session epoch (logging out existing sessions). The same command works for a local run with
`DATABASE_URL` pointing at the database.

### Upgrading an existing deployment

The first start with this version runs the rotation automatically and then puts the web UI in
setup mode. Read the one-time token from the logs, open `/setup`, and create a new admin
account. The old `ADMIN_PASSWORD`/`APP_DB_PASSWORD` values are no longer used.
