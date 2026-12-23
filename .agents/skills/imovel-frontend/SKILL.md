---
name: imovel-frontend
description: Use when changing the React/TypeScript/Vite/MUI triage UI in imobi-scrapper, including routes, session/admin guards, API/CSRF calls, offline queue, MUI components/theme, frontend build, and browser smoke verification.
---

# Frontend changes

Read `AGENTS.md`, `README.md` (Triage interface and Frontend sections), and inspect the relevant
files under `frontend/src/` before editing.

## Workflow

1. Keep the SPA as a Vite + React + TypeScript + MUI app. Source lives in `frontend/`; the
   generated bundle in `src/imovel/web/dist/` is **not versioned** and is built by Docker/CI and
   local scripts.
2. Use **pure MUI components** from `@mui/material` and icons from `@mui/icons-material` with the
   shared theme in `frontend/src/theme.ts` (`ThemeProvider`/`CssBaseline`, IBM Plex Sans, 12px
   radius, light/dark color schemes via CSS variables). Keep styling in the theme/`sx`, use MUI
   variants/severity props, and do not reintroduce legacy CSS files or ESLint disables. Use the
   shared `AppButton`, `AppIconButton` and `AppToggleButton` from `components/AppButton.tsx`,
   `components/AppIconButton.tsx` and `components/AppToggleButton.tsx` (40px
   high, including icon buttons) instead of raw `Button`/`IconButton`/`ToggleButton`. Note that
   MUI v9 requires layout/system styles inside `sx` (e.g. `alignItems`, `flexWrap`, `gap`) rather
   than direct component props. Keep one exported component per `.tsx` file, named exactly after
   the file (e.g. `ListingCard.tsx` exports `ListingCard`); private helpers stay in that file and
   shared non-component helpers live in `.ts` modules.
3. Build and lint locally before running the Python suite or starting the server:

   ```bash
   cd frontend
   npm ci --ignore-scripts
   npm run lint
   npm run build
   ```

   The Dockerfile’s `frontend` stage performs the same build before `pip wheel`.
4. Preserve API/auth contracts:
   - `/api/session` returns `authenticated`, `require_login`, `login_required`, `csrf`, and app
     settings;
   - mutations send the CSRF token in `X-CSRF-Token` (including when `authenticated=false` in
     open-login mode);
   - keep admin screens guarded and leave the offline triage queue functional;
   - preserve stable hooks used by browser automation/smoke scripts (`#card-{id}`,
     `[data-decision]`, `#listing-count`, `#toast`, `.deck-card.is-active`, etc.).
5. Keep layouts responsive at 320px, 390px and desktop: no horizontal overflow, no fixed tabbar
   covering action buttons, and no badges overlapping adjacent text. Validate with
   `npm run lint`, `npm run build`, `ruff check .`, `pytest -q`, and the Playwright smoke/geometry
   checks.
6. Do not commit `src/imovel/web/dist/`; verify `git status` only contains source changes.

## Guardrails

- Never change `frontend/package.json` dependency versions without updating
  `frontend/package-lock.json` and checking the security/build impact. MUI dependencies are pinned
  exactly (`@mui/material`, `@mui/icons-material`, `@emotion/react`, `@emotion/styled`).
- Do not put secrets, API keys, or production URLs in frontend code or fixtures.
- Keep Portuguese UI copy consistent with the existing product vocabulary.
