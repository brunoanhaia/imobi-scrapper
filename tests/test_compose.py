"""Static checks for the production compose contract."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _services(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))["services"]


def test_forwarded_allow_ips_defaults_to_loopback():
    env = _services("deploy.compose.yaml")["app"]["environment"]
    assert env["FORWARDED_ALLOW_IPS"].endswith("127.0.0.1}")
    assert env["FORWARDED_ALLOW_IPS"] != "${FORWARDED_ALLOW_IPS:-*}"


def test_no_podman_only_volume_flags():
    for name in ("deploy.compose.yaml", "docker-compose.yml"):
        for service in _services(name).values():
            for volume in service.get("volumes", []):
                assert not str(volume).endswith(":U")


def test_scrapers_disable_the_http_healthcheck():
    for name in ("deploy.compose.yaml", "docker-compose.yml"):
        scraper = _services(name)["scraper"]
        assert scraper.get("healthcheck", {}).get("disable") is True
        assert scraper.get("stop_grace_period")


def test_local_scraper_checks_the_maintenance_flag():
    command = " ".join(_services("docker-compose.yml")["scraper"]["command"])
    assert "maintenance" in command
    assert "trap" in command


def test_local_app_and_scraper_share_state():
    services = _services("docker-compose.yml")
    assert any("imovel_state:/app/data" in volume for volume in services["app"]["volumes"])
    assert any("imovel_state:/app/data" in volume for volume in services["scraper"]["volumes"])
    assert services["scraper"]["environment"]["STATE_DIR"] == "/app/data"


def test_dockerfile_pins_migrations_and_does_not_chown_the_venv():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "IMOVEL_MIGRATIONS_DIR=/app/migrations" in text
    assert "--no-deps /tmp/wheels/imovel_scrapper-*.whl" in text
    assert "chown -R imovel:imovel /app\n" not in text


def test_makefile_build_creates_the_tmpdir():
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "mkdir -p .tmp" in text


def test_dockerfile_has_web_and_scraper_targets():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "AS base" in text
    assert "FROM base AS web" in text
    assert "FROM base AS scraper" in text
    assert text.index("FROM base AS scraper") < text.index("playwright install")
    assert text.index("FROM base AS web") < text.index("playwright install")


def test_local_compose_builds_the_right_targets():
    services = _services("docker-compose.yml")
    assert services["app"]["build"]["target"] == "web"
    assert services["scraper"]["build"]["target"] == "scraper"
    deploy = _services("deploy.compose.yaml")
    assert "web-" in deploy["app"]["image"]
    assert "scraper-" in deploy["scraper"]["image"]


def test_compose_uses_init_and_interruptible_maintenance_sleep():
    """Compose services reap children and the maintenance loop wakes on SIGTERM."""
    services = _services("docker-compose.yml")
    for name in ("app", "backup", "scraper"):
        assert services[name].get("init") is True

    for name in ("docker-compose.yml", "deploy.compose.yaml"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert text.count("sleep 30 & wait $$! || true") >= 2
