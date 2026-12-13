# Deploy on Dockhand behind Traefik and TinyAuth

The production stack is `deploy.compose.yaml`. Dockhand builds the image and runs three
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

### Secrets (Dockhand Secrets or stack environment)

| Variable | Notes |
|---|---|
| `POSTGRES_PASSWORD` | strong random value |
| `DATABASE_URL` | built by `deploy.compose.yaml`; the entrypoint injects `POSTGRES_PASSWORD` percent-encoded, so special characters are safe |
| `ADMIN_PASSWORD` | strong random value |
| `ADMIN_SECRET_KEY` | strong random value (rotating it logs everyone out) |

### Non-secret environment

Copy `deploy/.env.example` and adjust:

- `POSTGRES_USER`, `POSTGRES_DB`;
- `ADMIN_USER`;
- `APP_DOMAIN` (hostname only, e.g. `imoveis.example.com`);
- `TRAEFIK_NETWORK`, `TRAEFIK_ENTRYPOINT`, `TRAEFIK_CERT_RESOLVER`, `TINYAUTH_MIDDLEWARE`;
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

1. Deploy the stack. `db` becomes healthy, `migrate` runs `alembic upgrade head` and exits,
   then `app` starts; `scraper` seeds the criteria/sources and starts the first collection.
2. Open `https://<APP_DOMAIN>/healthz` (through TinyAuth) — expect `{"status":"ok"}`.
3. Log in with `ADMIN_USER` / `ADMIN_PASSWORD`.
4. Check `/novos` and `/deck`, then `/backup` (see [backup-restore.md](backup-restore.md)).
5. Optionally enable Dockhand auto-sync so a push to `main` rebuilds and redeploys the stack.

## Update / rollback

- **Update**: push to `main`, then Dockhand *Deploy* (or let auto-sync run). The image is rebuilt
  and the stack redeployed; the named volumes keep the data.
- **After restoring egress** (for example after fixing a network change): clear the stale negative
  cache so failed photos are retried:
  `docker exec imovel-app sh -c 'rm -f /app/data/img-cache/*.miss'`. Browsers may keep showing a
  cached placeholder for up to one hour (`Cache-Control: max-age=3600`); a hard refresh clears it.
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
- `migrate` joins only `imovel_db`, runs once and exits. It uses the bootstrap-superuser
  `DATABASE_URL` (not `APP_DB_*`), because schema changes need DDL rights. If it fails, `app`,
  `scraper` and `notifier` do not start, so a broken migration cannot leave a half-deployed
  stack serving traffic.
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
- `FORWARDED_ALLOW_IPS` defaults to `*`, which trusts `X-Forwarded-For` from any peer. The app
  is not published outside the Docker network, but any container on the Traefik network could
  spoof the header. When the Traefik network CIDR is known, set it here (for example
  `FORWARDED_ALLOW_IPS=172.20.0.0/16`). The login throttle also keeps a per-username bucket,
  so rotating the header does not remove the account lockout.
- The app always accepts the `localhost`/`127.0.0.1` Host headers so the container healthcheck
  works; `ALLOWED_HOSTS` still restricts the public domain.
- Rotate the four secrets before the first deploy; never commit a real `.env`.
- Chromium tries its sandbox first. If the host kernel blocks unprivileged user namespaces,
  the scraper logs a warning and retries with `--no-sandbox`; set `BROWSER_NO_SANDBOX=true`
  to skip the attempt (the container still runs non-root with all capabilities dropped).

## Least-privilege database role

`POSTGRES_USER` is the cluster superuser created by the Postgres image, and by default the
application uses it for dumps and restores. A `.dump` is executable SQL, so a superuser role
turns "restore a backup" into arbitrary command execution inside the database container.

**New deployment (fresh `imovel_pgdata` volume):** set both `APP_DB_USER` and
`APP_DB_PASSWORD` (Dockhand Secrets or the stack environment) before the first start. The
`scripts/postgres-init.sh` init script creates a non-superuser role that owns the database and
the `public` schema, and `/app/app-entrypoint.sh` switches `DATABASE_URL` to it automatically.
The role is granted `pg_signal_backend` so the web restore can stop stale sessions. If the
variables are empty, nothing changes and the bootstrap superuser is used.

The `db` service mounts `./scripts/postgres-init.sh`; deploy from a repository checkout (or
keep that file next to `deploy.compose.yaml`).

**Existing deployment:** init scripts only run on an empty volume, so migrate manually as the
superuser, connected to the `imovel` database:

```sql
CREATE ROLE imovel_app LOGIN PASSWORD '<random value>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT pg_signal_backend TO imovel_app;      -- used to stop sessions before a restore
ALTER DATABASE imovel OWNER TO imovel_app;
ALTER SCHEMA public OWNER TO imovel_app;

-- Transfer existing objects explicitly. PostgreSQL 16 rejects REASSIGN OWNED for the
-- bootstrap role that initdb created, so change the owner per relation instead. Tables go
-- first: an owned sequence (SERIAL/IDENTITY) follows its table automatically, and trying to
-- ALTER it before the table fails with "sequence is linked to table".
DO $$
DECLARE obj record;
BEGIN
    FOR obj IN
        SELECT c.relkind, n.nspname AS schema_name, c.relname AS relation_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relowner = 'imovel'::regrole
          AND n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg\_%'
          AND c.relkind IN ('r', 'p', 'f', 'v', 'm')
    LOOP
        IF obj.relkind = 'm' THEN
            EXECUTE format('ALTER MATERIALIZED VIEW %I.%I OWNER TO imovel_app', obj.schema_name, obj.relation_name);
        ELSIF obj.relkind = 'v' THEN
            EXECUTE format('ALTER VIEW %I.%I OWNER TO imovel_app', obj.schema_name, obj.relation_name);
        ELSE
            EXECUTE format('ALTER TABLE %I.%I OWNER TO imovel_app', obj.schema_name, obj.relation_name);
        END IF;
    END LOOP;

    -- Only standalone sequences are still owned by the bootstrap role here.
    FOR obj IN
        SELECT n.nspname AS schema_name, c.relname AS relation_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relowner = 'imovel'::regrole
          AND c.relkind = 'S'
          AND n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg\_%'
    LOOP
        EXECUTE format('ALTER SEQUENCE %I.%I OWNER TO imovel_app', obj.schema_name, obj.relation_name);
    END LOOP;
END
$$;

-- Verify the transfer before switching credentials; this must return no rows.
SELECT n.nspname, c.relname
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relowner = 'imovel'::regrole
  AND n.nspname NOT IN ('pg_catalog', 'information_schema');
```

Then set `APP_DB_USER=imovel_app` and `APP_DB_PASSWORD=<the same value>` and recreate the app
and scraper containers. Keep the password raw in `APP_DB_PASSWORD`: the entrypoint percent-encodes
it only when building `DATABASE_URL`, so a value such as `p%40ss` stays literal in both places.
`scripts/backup.sh` uses the same pair for `pg_dump`/`pg_restore` when both are set, so
`make restore` keeps restored tables owned by the application role.
Run the migration on a maintenance window: a restore or a schema change
performed while the old role still owns objects will need the superuser. Dumps stay compatible
because both roles use `--no-owner --no-privileges`, and the app role can still dump and restore
its own database.
