---
name: imovel-frontend
description: Use when changing the React/TypeScript/Vite triage UI in imobi-scrapper, including routes, session/admin guards, API/CSRF calls, offline queue, styling, frontend build, and browser smoke verification.
---

# Frontend changes

Read `AGENTS.md`, `README.md` (Triage interface and Frontend sections), and inspect the relevant
files under `frontend/src/` before editing.

## Workflow

1. Keep the SPA as a Vite + React + TypeScript app. Source lives in `frontend/`; the generated
   bundle is written to `src/imovel/web/dist/` by `npm run build` and is never hand-edited.
   Follow the current repository/CI policy for whether the generated bundle is tracked.
2. Build and lint locally before running the Python suite or starting the server:
   ```bash
   cd frontend
   npm ci --ignore-scripts
   npm run lint
   npm run build
   ```
   The Dockerfile’s `frontend` stage performs the same build before `pip wheel` when the image
   builds the SPA itself.
3. Preserve API/auth contracts:
   - `/api/session` returns `authenticated`, `require_login`, `login_required`, `csrf`, and app
     settings;
   - mutations send the CSRF token in `X-CSRF-Token` (including when `authenticated=false` in
     open-login mode);
   - keep admin screens guarded and leave the offline triage queue functional;
   - do not reintroduce server-rendered legacy pages for app routes.
4. Follow existing React/TypeScript patterns and avoid ESLint rule disables. Prefer focused
   components/hooks and keep accessibility/mobile behavior intact.
5. Validate with `npm run lint`, `npm run build`, `ruff check .`, and `pytest -q`. For UI changes,
   run the browser smoke/e2e flow available in `scripts/e2e.py` or the local Playwright smoke
   script, checking console errors and the affected route(s).
6. Never hand-edit generated files under `src/imovel/web/dist/`; rebuild them and follow the
   current git/CI policy for tracked artifacts. Check `git status` only contains intended source
   changes.

## Guardrails

- Never change `frontend/package.json` dependency versions without updating
  `frontend/package-lock.json` and checking the security/build impact.
- Do not put secrets, API keys, or production URLs in frontend code or fixtures.
- Keep Portuguese UI copy consistent with the existing product vocabulary.
