# syntax=docker/dockerfile:1
# Build the SPA in a separate stage; the runtime images keep Node out. The generated
# src/imovel/web/dist bundle is not versioned and is copied into the Python image below.
FROM docker.io/library/node:26-trixie-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM docker.io/library/python:3.15-slim-trixie AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=America/Sao_Paulo \
    DEBIAN_FRONTEND=noninteractive \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    IMOVEL_MIGRATIONS_DIR=/app/migrations \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies are pinned inline (the analyzer cannot see pins inside -r files) and installed
# as wheels only. Chromium is installed only in the ``scraper`` target: the web container
# exposed through Traefik never needs a browser.
# postgresql-client-16 feeds the on-demand backup page; it must match the postgres:16 server.
# The base image is pinned to trixie so the PGDG suite below matches the Debian release.
# Rebuilds apply Debian security updates (glibc, OpenSSL, zstd, ...) before anything else.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl libatomic1 tzdata \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL --proto '=https' --tlsv1.2 https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends postgresql-client-16 \
    && python -m venv /app/.venv \
    && pip install --only-binary :all: --upgrade "pip==26.3" \
    && pip install --only-binary :all: --no-cache-dir \
        alembic==1.20.1 \
        brotli==1.2.1 \
        cryptography==51.0.1 \
        fastapi==0.168.3 \
        httpcore2==2.18.1 \
        httpx2==2.18.1 \
        itsdangerous==2.2.0 \
        jinja2==3.1.6 \
        playwright==1.66.1 \
        psycopg[binary]==3.3.10 \
        pydantic-settings==2.16.4 \
        pydantic==2.14.4 \
        python-multipart==0.0.37 \
        selectolax==1.0.2 \
        sqladmin==0.33.0 \
        sqlalchemy[asyncio]==2.1.10 \
        tenacity==9.2.1 \
        typer==0.29.5 \
        uvicorn[standard]==0.58.0 \
    && pip install --only-binary :all: --no-cache-dir "setuptools==84.2.1" \
    && rm -rf /var/lib/apt/lists/* \
    && py_tag="$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" \
    && rm -rf "/usr/local/lib/python${py_tag}/site-packages"

# Application code and packaging (changes on every commit).
# pip is build-time only: removing it and the build tree drops vendored libraries
# (msgpack/urllib3) and the source from the runtime image.
COPY pyproject.toml README.md LICENSE alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY --from=frontend /app/src/imovel/web/dist ./src/imovel/web/dist
COPY scripts/app-entrypoint.sh /app/app-entrypoint.sh
RUN pip wheel --no-deps --no-build-isolation --wheel-dir /tmp/wheels . \
    && pip install --only-binary :all: --no-deps /tmp/wheels/imovel_scrapper-*.whl \
    && rm -rf /tmp/wheels /app/src /app/build /app/*.egg-info \
    && rm -rf /app/.venv/lib/python*/site-packages/pip \
              /app/.venv/lib/python*/site-packages/pip-*.dist-info \
              /app/.venv/bin/pip /app/.venv/bin/pip3 /app/.venv/bin/pip3.* \
    && chmod 555 /app/app-entrypoint.sh \
    && useradd --create-home --uid 10001 imovel \
    && mkdir -p /app/data /app/.cache/img \
    && chown -R imovel:imovel /app/data /app/.cache \
    && chmod -R a-w /app/migrations
USER 10001
ENTRYPOINT ["/app/app-entrypoint.sh"]
CMD ["imovel", "serve"]

FROM base AS web
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["curl", "-fsS", "http://localhost:8000/healthz"]

FROM base AS scraper
USER 0
RUN playwright install --with-deps chromium \
    && chmod -R 755 /ms-playwright \
    && rm -rf /var/lib/apt/lists/*
USER 10001
