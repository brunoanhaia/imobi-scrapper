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
