# Agent skills (`imobi-scrapper`)

This repository ships its own predefined [Agent Skills](https://agentskills.io/) in
`.agents/skills/`. Each skill is a directory with a `SKILL.md` file. They are loaded on demand by
coding agents; no install step is required.

## Discovery across harnesses

- **OpenCode** reads `.agents/skills/` automatically and loads `AGENTS.md` via `opencode.json`.
- **Gemini CLI** reads `.agents/skills/` as its interoperable alias; `GEMINI.md` imports
  `AGENTS.md`.
- **OMP** follows `AGENTS.md` and `.omp/rules/agent-skills.md`.
- **Claude Code** follows `CLAUDE.md` and discovers `.claude/skills`, a symlink to
  `.agents/skills`.
- **Codex** and other `AGENTS.md`-compatible agents use `AGENTS.md` and `.agents/skills/`.

## Catalog

| Skill | Use when |
|---|---|
| `imovel-add-source` | Adding or debugging a source/platform, probe, source config, fixtures, parsing tests |
| `imovel-schema-backup` | Changing SQLAlchemy models, Alembic revisions, seed, backup/restore |
| `imovel-frontend` | Changing React/TypeScript/Vite/MUI UI, API/CSRF/offline behavior, frontend build |

## Optional third-party skills

Generic ecosystem skills are intentionally **not versioned** in this repository. If useful for a
task, install them per environment with the Agent Skills CLI or your harness's skill directory
(for example `npx skills add <source> --skill <skill>`), and review the upstream license and
security audit first. Do not commit installed third-party skills under `.agents/skills/`.

Recommended sources used while evaluating this repo:

| Skill | Source |
|---|---|
| `fastapi` | bundled in the pinned `fastapi` package (`fastapi/fastapi`) |
| `typer` | bundled in the pinned `typer` package (`fastapi/typer`) |
| `github-actions-hardening` | `github/awesome-copilot` |
| `multi-stage-dockerfile` | `github/awesome-copilot` |
| `postgresql-code-review` | `github/awesome-copilot` |
| `security-review` | `github/awesome-copilot` |
| `postgres-database-migration` | `timescale/pg-aiguide` |
| `playwright-best-practices` | `currents-dev/playwright-best-practices-skill` |
| `vercel-react-best-practices` | `vercel-labs/agent-skills` (ignore Next.js/SSR-only rules in this Vite SPA) |

## Updating skills

- Keep the `imovel-*` skills aligned with `AGENTS.md` and the repository docs.
- Use relative paths only and never include secrets or machine-specific paths in skills.
- Keep `.agents/skills/` limited to repository-specific skills; third-party skills belong in each
  developer/agent environment, not in this repository.
