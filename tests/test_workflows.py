"""Static checks for the CI/release guardrails."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_ci_runs_migrations_against_a_real_postgres():
    workflow = _load("ci.yml")
    postgres = workflow["jobs"]["postgres"]
    assert postgres["services"]["postgres"]["image"] == "postgres:16-alpine"
    steps = " ".join(str(step.get("run", "")) for step in postgres["steps"])
    assert "alembic upgrade head" in steps
    assert "alembic downgrade base" in steps


def test_release_is_gated_by_the_quality_workflow():
    release = _load("release.yml")
    assert release["jobs"]["quality"]["uses"] == "./.github/workflows/ci.yml"
    assert "quality" in release["jobs"]["build-and-push"]["needs"]


def test_manual_release_does_not_overwrite_latest_by_default():
    release = _load("release.yml")
    assert release[True]["workflow_dispatch"]["inputs"]["tag_latest"]["default"] is False


def test_release_builds_both_docker_targets():
    release = _load("release.yml")
    matrix = release["jobs"]["build-and-push"]["strategy"]["matrix"]["include"]
    assert {entry["target"] for entry in matrix} == {"web", "scraper"}
