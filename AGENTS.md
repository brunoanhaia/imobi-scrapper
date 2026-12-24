# AGENTS.md - imobi-scrapper

Repository guidelines for coding agents (**OpenCode**, **Gemini**, **Oh My Pi (OMP)**, and compatible tools).

## Role & Persona

You are a senior Python and DevOps engineer maintaining the `imobi-scrapper` real estate aggregation application and its deployment stack. Prioritize correctness, minimal focused diffs, security, and backward compatibility with existing backups and migrations.

## Available Tools & Commands

Use the workspace tools and repository commands below depending on the task:

- **`git`:** Inspect repository state (`git status`, `git diff`) and create isolated feature branches off `origin/main`.
- **`ruff check .`:** Verify Python lint and formatting rules before finishing code edits.
- **`pytest -q`:** Run the offline contract and web test suite against temporary SQLite databases.
- **`alembic`:** Inspect or generate database schema revisions under `migrations/versions/` when models change.
- **`make`:** Run repository helper targets (`make test`, `make lint`).
- **`docker compose` / `podman-compose`:** Build container images and manage local compose stacks.
- **`scripts/backup.sh`:** Perform Postgres custom-format dumps and guarded restores inside the database container.

## Agent Skills

Predefined skills live in `.agents/skills/` (one directory per skill with a `SKILL.md`). Load the
matching skill before changing an area it covers:

- **Repository-specific:** `imovel-add-source` (sources/probe/scrapers/fixtures),
  `imovel-schema-backup` (models/Alembic/seed/backup/restore), `imovel-frontend`
  (React/Vite/MUI UI, API/CSRF/offline, frontend build).
- **Optional external skills:** official/third-party skills are not versioned here; see
  `.agents/skills/README.md` for recommended sources and install notes.

Harness discovery:

- **OpenCode** auto-discovers `.agents/skills/` and loads this file via `opencode.json`.
- **Gemini CLI** uses `.agents/skills/` as its interoperable alias; `GEMINI.md` imports this file.
- **OMP** follows `.omp/rules/agent-skills.md`.
- **Claude Code** follows `CLAUDE.md` and discovers `.claude/skills` (symlink to `.agents/skills`).
- **Codex** and other `AGENTS.md`-compatible agents read this file and `.agents/skills/`.

Keep local skills aligned with this file and repository docs. Do not commit third-party skill
directories, secrets, or machine-specific paths.

## Boundaries & Constraints

- Do not commit or push directly to `main`, unless explicitly approved by the user.
- Do not force-push (`--force` or `-f`) to shared branches, unless explicitly confirmed by the user.
- Do not alter historical Alembic revisions under `migrations/versions/`, unless a history rewrite is explicitly approved.
- Do not commit real secrets, `.env` files, or production credentials; use synthetic placeholders in docs and generated tokens in tests.

## 1. Git & Branching Workflow

- **One branch per topic:** Create a dedicated branch for each topic, unless stacking onto an active Pull Request (PR).
- **Start from `origin/main`:** Fetch remote refs and branch from `origin/main` before making commits (unless continuing an explicit follow-up on the active PR branch):

  ```bash
  git fetch origin
  git checkout -b <type>/<short-slug> origin/main
  ```

  Use branch prefixes such as `feat/<slug>`, `fix/<slug>`, `refactor/<slug>`, `chore/<slug>`, or `docs/<slug>`.
- **Conventional Commits:** Format commit messages with Conventional Commits (`feat:`, `fix:`, `chore(deps):`, `refactor:`, `docs:`, `test:`) for `release-please` (`release-please-config.json`). Omit `!` or `BREAKING CHANGE:` unless a major version bump is intended.

## 2. Naming & Domain Conventions

- **Repository vs. current runtime names:** The GitHub repository is `imobi-scrapper`, while the current packaged distribution in `pyproject.toml` is `imovel-scrapper` (wheel `imovel_scrapper-*.whl`).
- **Current Python package & Command-Line Interface (CLI):** The package lives under `src/imovel/` and exposes the `imovel` command (`imovel seed`, `imovel scrape`, `imovel serve`).
- **Current Compose and Database (DB) defaults:** Local and deploy stacks default to `imovel` (`imovel-db`, `imovel-app`, `imovel-scraper`, `imovel_pgdata`, `imovel_state`).
- **Coordinated renames:** When a dedicated PR migrates names toward `imobi` or `imobi-scrapper`, update packaging, Docker, Continuous Integration (CI), and Compose files together, unless scoped more narrowly.
- **Intentional exceptions (keep as-is unless explicitly requested):**
  - Web listing detail routes `/imovel/{listing_id}` and `/imovel/{listing_id}/extra` (Portuguese domain noun).
  - Third-party portals/platforms and their identifiers (`Imovelweb`, `imovelweb`, `imovelweb.com.br`, `imgbr.imovelwebcdn.com`, `Imoview`, `imoview_api`, `opcaoimovel`).
  - External listing URLs in scrapers/tests and captured markup under `tests/fixtures/**`.

## 3. Database, Migrations & Cross-Version Backup Compatibility

- **Bidirectional `.dump` compatibility:** Keep `.dump` backups mutually restorable across versions (including `imovel-*.dump` archives), unless an explicit breaking migration plan is approved by the user.
- **Role/DB-agnostic dumps:** Keep `--no-owner --no-privileges` on `pg_dump` and `pg_restore` in `src/imovel/backup.py`, unless preserving role ownership is required.
- **Target database restores:** Keep `pg_restore --dbname <current_db>` without `--create` in both `src/imovel/backup.py` and `scripts/backup.sh`, unless explicitly redesigned.
- **Safe restore lifecycle:**
  - Keep `SAFETY_PREFIX = "pre-restore-"` unchanged unless migrating stored safety-dump filenames in the same change.
  - Avoid pruning archives before `pg_restore` in `scripts/backup.sh` so older files stay intact during restoration, unless retention behavior is redesigned.
  - Keep `seed()` idempotent so existing `triage` or `criteria` rows are preserved, unless a reset command is explicitly requested.
- **Test coverage:** Include regression tests in `tests/test_web.py` when modifying models, migrations, or backup/restore behavior, unless no code paths are affected.

## 4. Dependency Pinning & CI/Docker Security

- **Synchronized exact pins (`==`):** Keep exact dependency versions aligned across `pyproject.toml`, `requirements.txt`, `Dockerfile`, and `.github/workflows/ci.yml`, except for dev-only tools (`pytest`, `ruff`).
- **Binary-only installs:** `Dockerfile` and `.github/workflows/ci.yml` use `--only-binary :all:` on Python 3.15; keep inline pins in both files and verify wheel availability when bumping versions.
- **GitHub Actions hardening:**
  - Pin each action (`uses:`) to a 40-character Secure Hash Algorithm (SHA) commit hash with a `# vX.Y.Z` comment, unless testing an internal prototype approved by the user.
  - Keep top-level `permissions: {}` and grant minimal per-job permissions.
  - Set `persist-credentials: false` on `actions/checkout` unless a subsequent step explicitly needs persisted git credentials.
  - Avoid `sudo`, hardcoded secrets, or direct `${{ ... }}` interpolation of untrusted inputs inside `run:` scripts, unless explicitly authorized.

## 5. Code Quality & Verification

- **Lint & style:** Follow Ruff (`ruff check .`, `target-version = "py312"`, `line-length = 110`, rules `E` (`pycodestyle`), `F` (`Pyflakes`), `I` (`isort`), `pyupgrade (UP)`, `B` (`flake8-bugbear`)) and Python Enhancement Proposal (PEP) 257 docstrings (`setup.cfg`).
- **Static analysis & security:**
  - Compare passwords, tokens, and Cross-Site Request Forgery (CSRF) tokens using `secrets.compare_digest`.
  - Build dynamic Structured Query Language (SQL) identifiers safely with `psycopg.sql.Identifier` and `sql.Literal`.
  - Apply restrictive permissions (`0o700`) on temporary executable scripts and generate test credentials dynamically via `secrets.token_hex`.
  - Keep cognitive complexity low by extracting focused helpers.
- **Review findings:** Fix every CodeRabbit, Codacy and SonarCloud finding before merging; for a false positive, reply on the PR thread explaining why.
- **Line endings:** Keep Line Feed (LF) endings (`\n`) per `.gitattributes` (critical for `scripts/backup.sh` and `.github/workflows/*.yml`).
- **Frontend:** Prefer pure MUI components (`@mui/material`, `@mui/icons-material`) with the shared custom MUI theme in `frontend/src/theme.ts` (MUI-docs-inspired palette, IBM Plex Sans, 12px radius, light/dark color schemes); keep styling in the theme/`sx`, use the shared `components/AppButton.tsx`, `components/AppIconButton.tsx` and `components/AppToggleButton.tsx` button wrappers (40px), avoid custom CSS files, do not disable ESLint rules, keep one exported component per `.tsx` file named exactly after the file (e.g. `ListingCard.tsx` exports `ListingCard`; private helpers stay in that file and shared non-component helpers live in `.ts` modules), and keep exact dependency versions in `frontend/package.json`/`frontend/package-lock.json`.
- **Tests:** Run `pytest -q` for the offline suite before finalizing code changes (mark network tests with `@pytest.mark.live`); if local tooling is unavailable, report the gap clearly.

## 6. Agent Environment & Team Conventions

- **Language:** The user communicates in Brazilian Portuguese; reply in pt-BR unless a file or API requires English.
- **Ask before installing:** Do not install packages, global CLIs or system tools without explicit user approval. Report the missing dependency instead of installing it.
- **Shared workstation toolchain:** Node.js v26 / npm 12 are available (run `npm ci` in `frontend/` before building or linting). Python dev tools (`pytest`, `ruff`) and a project venv are not installed, so the Python suite runs in CI; report the local gap instead of installing.
- **Updating PR descriptions:** `gh pr edit` fails with a Projects (classic) GraphQL deprecation error in this environment; update the PR body via `gh api --method PATCH repos/<owner>/<repo>/pulls/<number> -F body=@<file>`.
- **Shared knowledge:** conventions that apply to every agent belong in this file (or `.agents/skills/` for procedures), not in individual agent memories.
