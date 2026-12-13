"""Keep the runtime pins synchronized across packaging, requirements, Docker and CI."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = re.compile(r'["\']?([A-Za-z0-9_.-]+)(?:\[[^]]+\])?==([^"\'\\\s]+)["\']?')
IGNORED = {"pip", "pip-audit", "setuptools", "pytest", "ruff"}


def _pins(text: str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for match in PIN.finditer(text):
        name, version = match.group(1).lower(), match.group(2)
        if name not in IGNORED:
            pins[name] = version
    return pins


def _pyproject() -> dict[str, str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return _pins("\n".join(data["project"]["dependencies"]))


def _requirements() -> dict[str, str]:
    return _pins((ROOT / "requirements.txt").read_text(encoding="utf-8"))


def _dockerfile() -> dict[str, str]:
    return _pins((ROOT / "Dockerfile").read_text(encoding="utf-8"))


def _ci() -> dict[str, str]:
    return _pins((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))


def test_runtime_pins_are_identical_everywhere():
    runtime = _pyproject()
    requirements = _requirements()
    dockerfile = _dockerfile()
    ci = _ci()

    assert runtime, "pyproject.toml has no runtime dependencies"
    assert runtime == requirements
    for name, version in runtime.items():
        assert dockerfile.get(name) == version, f"{name} differs in Dockerfile"
        assert ci.get(name) == version, f"{name} differs in ci.yml"
