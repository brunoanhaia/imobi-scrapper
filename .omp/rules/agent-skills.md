# Agent Skills (`imobi-scrapper`)

Follow the full specification in [`AGENTS.md`](../../AGENTS.md). Repository skills live in
`.agents/skills/` and are loaded on demand.

- Consult the matching skill before changing an area it covers:
  - `imovel-add-source` — sources, probe, scrapers, fixtures, parsing tests;
  - `imovel-schema-backup` — models, Alembic migrations, seed, backup/restore;
  - `imovel-frontend` — React/Vite UI, API/CSRF/offline behavior, frontend build;
  - `fastapi` / `typer` — official skills for the pinned API/CLI versions;
  - `github-actions-hardening` / `multi-stage-dockerfile` — CI, release workflows and Dockerfile;
  - `postgresql-code-review` / `postgres-database-migration` — SQL, schema and migration review;
  - `playwright-best-practices` — browser/E2E/smoke test changes;
  - `vercel-react-best-practices` — React performance review (ignore Next.js/SSR-only rules);
  - `security-review` — auth, session, CSRF, secrets and API security review.
- Keep third-party skills intact; update upstream commits, audits, license files and
  `.agents/skills/README.md` together. Do not put secrets or machine-specific paths in skills.
