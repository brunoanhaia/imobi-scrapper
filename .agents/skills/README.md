# Agent skills (`imobi-scrapper`)

This repository ships predefined [Agent Skills](https://agentskills.io/) in `.agents/skills/`.
Each skill is a directory with a `SKILL.md` file (plus optional `references/`, `scripts/` and
`assets/`). They are loaded on demand by coding agents; no install step is required.

## Discovery across harnesses

- **OpenCode** reads `.agents/skills/` automatically and loads `AGENTS.md` via `opencode.json`.
- **Gemini CLI** reads `.agents/skills/` as its interoperable alias; `GEMINI.md` imports
  `AGENTS.md`.
- **OMP** follows `AGENTS.md` and `.omp/rules/agent-skills.md`.
- **Claude Code** follows `CLAUDE.md` and discovers `.claude/skills`, a symlink to
  `.agents/skills`.
- **Codex** and other `AGENTS.md`-compatible agents use `AGENTS.md` and `.agents/skills/`.

## Catalog

### Repository-specific skills

| Skill | Use when |
|---|---|
| `imovel-add-source` | Adding or debugging a source/platform, probe, source config, fixtures, parsing tests |
| `imovel-schema-backup` | Changing SQLAlchemy models, Alembic revisions, seed, backup/restore |
| `imovel-frontend` | Changing React/TypeScript/Vite UI, API/CSRF/offline behavior, frontend build |

### Official dependency skills

Copied from the exact package versions pinned in `pyproject.toml` / `requirements.txt`:

| Skill | Version | Source | License |
|---|---|---|---|
| `fastapi` | `0.168.0` | `fastapi` package / `fastapi/fastapi` | MIT — `licenses/fastapi-LICENSE` |
| `typer` | `0.29.3` | `typer` package / `fastapi/typer` | MIT — `licenses/typer-LICENSE` |

### Curated third-party skills

| Skill | Source commit | License | Upstream audit (skills.sh, 2026-12-20) |
|---|---|---|---|
| `github-actions-hardening` | `github/awesome-copilot` `ccf3a00b8ff9e1f885aa0b6d6599d04ec11d226b` | MIT — `licenses/github-awesome-copilot-LICENSE` | Gen Agent Trust Hub / Socket / Snyk pass |
| `multi-stage-dockerfile` | `github/awesome-copilot` `ccf3a00b8ff9e1f885aa0b6d6599d04ec11d226b` | MIT — `licenses/github-awesome-copilot-LICENSE` | Gen Agent Trust Hub / Socket / Snyk pass |
| `postgresql-code-review` | `github/awesome-copilot` `ccf3a00b8ff9e1f885aa0b6d6599d04ec11d226b` | MIT — `licenses/github-awesome-copilot-LICENSE` | Gen Agent Trust Hub / Socket / Snyk pass |
| `security-review` | `github/awesome-copilot` `ccf3a00b8ff9e1f885aa0b6d6599d04ec11d226b` | MIT — `licenses/github-awesome-copilot-LICENSE` | Gen Agent Trust Hub / Socket / Snyk pass |
| `postgres-database-migration` | `timescale/pg-aiguide` `973ba41773a676669857252c3d84e650e66fcf4b` | Apache-2.0 — `licenses/timescale-pg-aiguide-LICENSE` | Gen Agent Trust Hub / Socket / Snyk pass |
| `playwright-best-practices` | `currents-dev/playwright-best-practices-skill` `0b75b5835a87de1fdd202ba965f3bc5a27738fdf` | MIT — `licenses/currents-playwright-best-practices-skill-LICENSE.md` | Gen Agent Trust Hub / Socket / Snyk pass |
| `vercel-react-best-practices` | `vercel-labs/agent-skills` `18e8440f8e9eebe072fe1617bf19af957e942a97` | MIT (declared in `SKILL.md`; upstream has no standalone LICENSE file) | Gen Agent Trust Hub / Socket / Snyk pass |

## Updating skills

- **Official skills:** when bumping `fastapi` or `typer`, re-extract the bundled skill from the
  new pinned package and update the version table above.
- **Third-party skills:** fetch the selected directory from the upstream repository at the new
  commit, re-check the skills.sh security audit, replace the whole skill directory (including
  `references/`), and update the commit/license table and `NOTICE.md`.
- **Local skills:** keep them aligned with `AGENTS.md` and repository docs; use relative paths
  only and never include secrets or machine-specific paths.
- Keep all copied license files under `.agents/skills/licenses/`; see `NOTICE.md` for
  attribution.
