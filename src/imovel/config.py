"""Application settings, loaded from environment variables and an optional ``.env`` file."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = f"sqlite:///{DATA_DIR / 'imovel.db'}"
    # Postgres connection pool (ignored for SQLite).
    db_pool_size: int = 5
    db_max_overflow: int = 10

    admin_user: str = "admin"
    admin_password: str = "admin"
    admin_secret_key: str = "insecure-development-key"

    criteria_min_price: int = 100_000
    criteria_max_price: int = 600_000

    rate_limit_seconds: float = 3.0
    max_pages_per_source: int = 90
    max_items_per_run: int = 1500
    # Hard cap for a scraped page/API body (10 MB by default).
    max_response_bytes: int = 10 * 1024 * 1024
    request_timeout: float = 40.0
    max_retries: int = 3
    # How long Chromium waits for late rendering after the DOM is ready (browser scrapers).
    browser_settle_ms: int = 1500

    tz: str = "America/Sao_Paulo"
    log_level: str = "INFO"

    # Reverse proxy / public deployment.
    session_https_only: bool = False
    allowed_hosts: str = ""
    # Signing-cookie lifetime. Short enough that a copied cookie expires, long enough for a
    # daily-use triage UI.
    session_max_age_seconds: int = 7 * 24 * 3600
    # Idle timeout; every authenticated page request refreshes the session timestamp.
    session_idle_seconds: int = 12 * 3600
    # Escape hatch for local development with the shipped placeholder credentials.
    allow_insecure_defaults: bool = False
    # Chromium tries the sandbox first and falls back to --no-sandbox when the container
    # cannot use it. Set true to skip the attempt on kernels that block user namespaces.
    browser_no_sandbox: bool = False

    # On-demand backup page: dumps are downloaded by the browser and restores are uploaded.
    backup_enabled: bool = True
    backup_dir: str = "data/backups"
    backup_max_upload_mb: int = 512
    backup_timeout_seconds: int = 300
    state_dir: str = "data"

    # On-demand image proxy (portals block hotlinking and some CDNs must be size-rewritten).
    images_allowed_hosts: tuple[str, ...] = (
        "cdn.chavesnamao.com.br",
        "chavesnamao.com.br",
        "img.kenlo.io",
        "imgs.kenlo.io",
        "cdn.imoview.com.br",
        "resizedimgs.vivareal.com",
        "resizedimgs.zapimoveis.com.br",
        "img.olx.com.br",
        "images.olx.com.br",
        "imgbr.imovelwebcdn.com",
        "naventcdn.com",
        "http2.mlstatic.com",
        "imovelweb.com.br",
    )
    images_cache_dir: str = "data/img-cache"
    images_cache_max_mb: int = 2048
    images_max_bytes: int = 8 * 1024 * 1024
    images_negative_ttl_seconds: int = 86400
    # Extra CDN hosts for sources you add, comma-separated (merged with the defaults).
    images_extra_hosts: str = ""
    # Images sit in the page path, so they get a much shorter budget than a scrape request.
    images_timeout: float = 10.0
    # Remove negative-cache markers on startup so a fixed egress starts serving images again.
    images_clear_misses_on_start: bool = True

    # Deal insights shown on cards.
    new_listing_hours: int = 48
    price_drop_min_pct: float = 1.0
    price_drop_min_abs: int = 1000
    stale_listing_days: int = 14
    market_window_days: int = 90
    market_min_sample: int = 5

    # Telegram digest. ``DIGEST_ENABLED=false`` is a hard kill switch for the whole channel.
    digest_enabled: bool = True
    digest_hour: int = 8
    digest_timezone: str = "America/Sao_Paulo"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    # 32-byte urlsafe base64 key used by Fernet for the token stored in the database.
    settings_encryption_key: str = ""
    notifier_interval_seconds: int = 300
    source_stale_hours: int = 24

    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    )

    @property
    def allowed_host_list(self) -> list[str]:
        hosts = [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]
        # The container healthcheck talks to localhost with a Host header that is not the
        # public domain; accept it without weakening the domain restriction.
        return [*hosts, "localhost", "127.0.0.1"] if hosts else []

    @property
    def session_cookie(self) -> str:
        """Use the ``__Host-`` prefix on HTTPS so sibling subdomains cannot set the cookie."""
        return "__Host-session" if self.session_https_only else "session"

    @property
    def has_empty_secrets(self) -> bool:
        """True when a secret was left blank (an empty password or signing key is unusable)."""
        return not self.admin_password or not self.admin_secret_key

    @property
    def uses_insecure_defaults(self) -> bool:
        """True when the shipped placeholder credentials or an empty secret is in use."""
        return (
            self.admin_password in {"admin", "change-me"}
            or self.admin_secret_key in {"insecure-development-key", "change-me-too"}
            or self.has_empty_secrets
        )

    @model_validator(mode="after")
    def _reject_development_secrets(self) -> Settings:
        """Refuse the shipped development secrets once a public host is configured."""
        if not self.allowed_hosts or self.allow_insecure_defaults:
            return self
        if self.uses_insecure_defaults:
            raise ValueError(
                "ADMIN_PASSWORD/ADMIN_SECRET_KEY are still development defaults; "
                "set strong values or ALLOW_INSECURE_DEFAULTS=true for local development"
            )
        return self

    @property
    def allowed_image_hosts(self) -> tuple[str, ...]:
        extras = tuple(
            host.strip() for host in self.images_extra_hosts.split(",") if host.strip()
        )
        return (*self.images_allowed_hosts, *extras)

    @property
    def default_min_price(self) -> Decimal:
        return Decimal(self.criteria_min_price)

    @property
    def default_max_price(self) -> Decimal:
        return Decimal(self.criteria_max_price)


def get_settings() -> Settings:
    return Settings()
