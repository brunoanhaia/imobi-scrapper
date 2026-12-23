# Agent Skills (`imobi-scrapper`)

Follow the full specification in [`AGENTS.md`](../../AGENTS.md). Repository skills live in
`.agents/skills/` and are loaded on demand.

- Consult the matching skill before changing an area it covers:
  - `imovel-add-source` — sources, probe, scrapers, fixtures, parsing tests;
  - `imovel-schema-backup` — models, Alembic migrations, seed, backup/restore;
  - `imovel-frontend` — React/Vite/MUI UI, API/CSRF/offline behavior, frontend build.
- Third-party/official ecosystem skills are not versioned in this repository; see
  `.agents/skills/README.md` for recommended sources and install notes.
- Keep local skills aligned with `AGENTS.md` and repository docs. Do not put secrets or
  machine-specific paths in skills.
