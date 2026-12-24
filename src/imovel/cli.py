"""Command line interface (typer)."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import UTC
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import typer
from sqlalchemy import func, select

from . import __version__
from .admin_account import mark_setup_complete, update_admin_credentials
from .config import get_settings
from .db import ensure_schema, session_scope
from .digest import run as run_digest
from .health import source_health
from .http import HttpError
from .imaging import ImageError, ImageProxy
from .models import Listing, Run, Source, Triage
from .normalize import absolute_image_url
from .pipeline import run_all
from .probe import probe as run_probe
from .secrets import SETUP_TOKEN_FILENAME, remove_secret
from .seed import seed as run_seed
from .sessions import EPOCH_FILENAME, SessionEpoch
from .sources import describe_types, load_all

app = typer.Typer(help="Aggregate for-sale real estate listings in Rio Claro/SP.", no_args_is_help=True)
admin_app = typer.Typer(help="Manutenção da conta de administrador.")
app.add_typer(admin_app, name="admin")


@app.callback(invoke_without_command=True)
def main(
    version: bool = typer.Option(
        False, "--version", help="Mostra a versão da aplicação e sai.", is_eager=True
    ),
) -> None:
    """Common command-line options."""
    if version:
        typer.echo(__version__)
        raise typer.Exit()


def _setup_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        stream=sys.stderr,
    )


@app.command()
def version() -> None:
    """Print the application version."""
    typer.echo(__version__)


@admin_app.command("reset")
def admin_reset(username: str = typer.Option("admin", "--username")) -> None:
    """Create or reset the administrator password (recovery path)."""
    _setup_logging()
    settings = get_settings()
    ensure_schema(settings)
    password = typer.prompt("Nova senha do administrador", hide_input=True, confirmation_prompt=True)
    try:
        update_admin_credentials(settings, username, password)
    except ValueError as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from error
    mark_setup_complete(settings)
    remove_secret(Path(settings.state_dir) / SETUP_TOKEN_FILENAME)
    SessionEpoch(Path(settings.state_dir) / EPOCH_FILENAME).rotate()
    typer.echo("Senha do administrador atualizada.")


@app.command()
def seed() -> None:
    """Create tables, default criteria and starter sources (idempotent)."""
    _setup_logging()
    stats = run_seed(get_settings())
    typer.echo(json.dumps(stats, indent=2))


@app.command()
def scrape(
    source: list[str] | None = typer.Option(None, "--source", "-s", help="Only these source ids."),
    min_price: int | None = typer.Option(None, "--min-price", help="Override criteria min price."),
    max_price: int | None = typer.Option(None, "--max-price", help="Override criteria max price."),
) -> None:
    """Collect every enabled source (or the selected ones)."""
    limit = 9_999_999_999  # NUMERIC(12, 2)
    for name, value in (("--min-price", min_price), ("--max-price", max_price)):
        if value is not None and not 0 <= value <= limit:
            typer.echo(f"{name} must be between 0 and {limit}", err=True)
            raise typer.Exit(2)
    if min_price is not None and max_price is not None and min_price > max_price:
        typer.echo("--min-price must be <= --max-price", err=True)
        raise typer.Exit(2)
    _setup_logging()
    settings = get_settings()
    only = set(source) if source else None
    try:
        runs = run_all(settings, only=only, min_price=min_price, max_price=max_price)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    if not runs:
        typer.secho("no source ran (check `imovel sources`)", fg=typer.colors.YELLOW)
        raise typer.Exit(code=1)

    failures = 0
    typer.echo("")
    typer.echo(f"{'SOURCE':<20} {'STATUS':<8} {'FETCH':>6} {'KEPT':>6} {'NEW':>5} {'OUT':>5} {'DUP/OOS':>8}")
    for run in runs:
        typer.echo(
            f"{run.source_id:<20} {run.status:<8} {run.fetched:>6} {run.kept:>6} "
            f"{run.created:>5} {run.skipped_out_of_range:>5} "
            f"{run.skipped_invalid + run.skipped_out_of_scope:>8}"
        )
        if run.status == "failed":
            failures += 1
            typer.secho(f"  error: {run.error}", fg=typer.colors.RED)

    if failures:
        raise typer.Exit(code=1)


@app.command()
def sources() -> None:
    """List configured sources and their last run."""
    _setup_logging()
    settings = get_settings()
    with session_scope(settings) as session:
        rows = session.scalars(select(Source).order_by(Source.id)).all()
        if not rows:
            typer.echo("no sources configured; run `imovel seed` first")
            return
        for source in rows:
            last = session.scalar(
                select(Run)
                .where(Run.source_id == source.id)
                .order_by(Run.started_at.desc())
                .limit(1)
            )
            state = "enabled" if source.enabled else "disabled"
            last_txt = "never run"
            if last and last.started_at is not None:
                stamp = last.started_at
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=UTC)
                stamp = stamp.astimezone(ZoneInfo(settings.tz))
                last_txt = f"{stamp:%Y-%m-%d %H:%M} {last.status} kept={last.kept}"
            typer.echo(f"{source.id:<20} {source.type:<14} {state:<9} {last_txt}")


@app.command()
def types() -> None:
    """List registered scraper types and their capabilities."""
    load_all()
    typer.echo(json.dumps(describe_types(), indent=2, ensure_ascii=False))


@app.command()
def probe(
    url: str = typer.Argument(..., help="Listing page URL of the site to inspect."),
    city: str = typer.Option("Rio Claro", "--city"),
) -> None:
    """Fingerprint a site and suggest the scraper type + config."""
    _setup_logging()
    if urlsplit(url).scheme.lower() not in {"http", "https"}:
        typer.echo("use an http:// or https:// URL", err=True)
        raise typer.Exit(2)
    try:
        result = run_probe(url, get_settings(), city=city)
    except (HttpError, ValueError) as error:
        typer.echo(f"não foi possível inspecionar {url}: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"url ............ {result.url}")
    typer.echo(f"status ......... {result.status}")
    typer.echo(f"size ........... {result.size} bytes")
    typer.echo(f"title .......... {result.title}")
    typer.echo(f"type sugerido .. {result.suggested_type} (confidence: {result.confidence})")
    typer.echo(f"evidencias ..... {', '.join(result.evidence) or '-'}")
    typer.echo("config sugerida:")
    typer.echo(
        json.dumps({"type": result.suggested_type, **result.suggested_config}, indent=2, ensure_ascii=False)
    )


@app.command()
def duplicates(
    min_sources: int = typer.Option(2, "--min-sources", help="Distinct sources per group."),
    limit: int = typer.Option(30, "--limit"),
) -> None:
    """Show listings that appear on more than one source (cross-site dedupe)."""
    _setup_logging()
    settings = get_settings()
    from .report import find_cross_source_groups

    with session_scope(settings) as session:
        groups = find_cross_source_groups(session, min_sources=min_sources, limit=limit)

    if not groups:
        typer.echo("no cross-source groups found yet")
        return

    for group in groups:
        typer.echo(f"\n[{group.group_key}] {group.describe()}")
        for listing in group.listings:
            price = f"{listing.price:<12}" if listing.price is not None else "-"
            typer.echo(f"   {listing.source_id:<16} R$ {price} {listing.url}")


@app.command()
def check_links(
    limit: int = typer.Option(30, "--limit", help="How many links to validate this run."),
    source: str | None = typer.Option(None, "--source", "-s", help="Only this source id."),
) -> None:
    """Validate listing URLs; pages returning 404/410 are deactivated."""
    _setup_logging()
    from .links import check_links as run_check

    settings = get_settings()
    if limit <= 0:
        typer.echo("--limit must be positive", err=True)
        raise typer.Exit(2)
    if source is not None:
        with session_scope(settings) as session:
            if session.get(Source, source) is None:
                typer.echo(f"unknown source: {source}", err=True)
                raise typer.Exit(2)
    result = run_check(settings, limit=limit, source_id=source)
    typer.echo(result.summary())


@app.command()
def repair_urls(
    dry_run: bool = typer.Option(False, "--dry-run", help="Only report what would change."),
) -> None:
    """Make stored listing and image URLs absolute using each source host."""
    _setup_logging()
    from .repair import repair_relative_urls

    stats = repair_relative_urls(get_settings(), dry_run=dry_run)
    typer.echo(" ".join(f"{key}={value}" for key, value in stats.items()))


@app.command()
def prune(
    runs: int = typer.Option(500, "--runs", help="Keep the newest N run rows."),
    history_days: int = typer.Option(730, "--history-days", help="Drop price history older than N days."),
    events: int = typer.Option(5000, "--events", help="Keep the newest N triage events."),
) -> None:
    """Delete old audit/history rows so the database does not grow forever."""
    _setup_logging()
    from .maintenance import prune as run_prune

    if runs < 0 or history_days < 0 or events < 0:
        typer.echo("retention values must be non-negative", err=True)
        raise typer.Exit(2)
    stats = run_prune(
        get_settings(), keep_runs=runs, history_days=history_days, keep_events=events
    )
    typer.echo(" ".join(f"{key}={value}" for key, value in stats.items()))


@app.command()
def digest(
    dry_run: bool = typer.Option(False, "--dry-run", help="Only print the digest."),
    force: bool = typer.Option(False, "--force", help="Send even outside the configured hour."),
) -> None:
    """Build and send the daily Telegram digest."""
    _setup_logging()
    result = run_digest(get_settings(), dry_run=dry_run, force=force)
    if dry_run:
        typer.echo(str(result.get("text") or result))
    else:
        typer.echo(" ".join(f"{key}={value}" for key, value in result.items() if key != "text"))


@app.command()
def doctor() -> None:
    """Check database, sources and image-cache readiness."""
    _setup_logging()
    settings = get_settings()
    with session_scope(settings) as session:
        rows = source_health(session, settings)
    for row in rows:
        typer.echo(
            f"{row['id']:<16} {row['verdict']:<9} kept={row['kept']} "
            f"failed={row['failed_requests']} last={row['last_run_at'] or '-'}"
        )


@app.command()
def check_images(
    limit: int = typer.Option(10, "--limit", help="How many stored photos to probe."),
) -> None:
    """Probe a sample of stored photos through the same proxy used by the web UI."""
    _setup_logging()
    settings = get_settings()
    with session_scope(settings) as session:
        hosts = {
            source.id: str(source.config.get("host") or "")
            for source in session.scalars(select(Source))
            if isinstance(source.config, dict)
        }
        photos = [
            (listing.source_id, photo)
            for listing in session.scalars(
                select(Listing).where(Listing.is_active.is_(True)).limit(limit)
            )
            for photo in (listing.photos or [])[:1]
        ]
    ok = failed = 0
    with ImageProxy(settings, cache_dir=Path(settings.images_cache_dir)) as proxy:
        for source_id, photo in photos:
            try:
                url = absolute_image_url(hosts.get(source_id), photo)
                if url is None:
                    raise ImageError("invalid stored photo URL")
                proxy.fetch(url, width=640)
                ok += 1
            except ImageError as exc:
                failed += 1
                typer.echo(f"falhou: {type(exc).__name__}")
    typer.echo(f"ok={ok} failed={failed}")


@app.command()
def stats() -> None:
    """Quick counters for the database."""
    _setup_logging()
    settings = get_settings()
    with session_scope(settings) as session:
        listings = session.query(Listing).count()
        active = session.query(Listing).filter(Listing.is_active.is_(True)).count()
        triaged = session.query(Triage).filter(Triage.seen.is_(True)).count()
        min_price, max_price = session.execute(
            select(func.min(Listing.price), func.max(Listing.price))
        ).one()
    typer.echo(
        f"listings={listings} active={active} seen={triaged} "
        f"min={min_price if min_price is not None else '-'} "
        f"max={max_price if max_price is not None else '-'}"
    )


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host"),  # nosec B104 - LAN access on purpose
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(False, "--reload"),
) -> None:
    """Run the web UI (/admin) with uvicorn."""
    _setup_logging()
    import uvicorn

    from .server import create_app

    settings = get_settings()

    target = "imovel.server:create_app" if reload else create_app(settings)
    uvicorn.run(
        target,
        factory=reload,
        host=host,
        port=port,
        reload=reload,
        proxy_headers=True,
        forwarded_allow_ips=os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1"),
    )


if __name__ == "__main__":
    app()


_ = Decimal
