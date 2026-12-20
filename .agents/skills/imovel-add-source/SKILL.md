---
name: imovel-add-source
description: Use when adding, changing, or debugging a real-estate listing source/scraper in imobi-scrapper, including probe output, source configuration, new scraper modules, fixtures, parsing tests, and enabling a source safely.
---

# Adding or changing a source

Read `docs/adding-a-source.md` and `AGENTS.md` first. Prefer configuration over code: only create
a new scraper module when the site is a genuinely new platform or needs custom behavior.

## Workflow

1. Run `imovel probe <url>` on a real sale/search page and capture the suggested type and
   markers. Do not guess selectors or API hosts.
2. Choose the lowest level that works:
   - **Level 1** — known platform (`kenlo_api`, `imoview_api`, `json_ld`, etc.) as a `source`
     row/config; keep `enabled: false` until verified.
   - **Level 2** — bespoke HTML with `generic_html` selectors; use the correct `encoding` for
     legacy sites.
   - **Level 3** — new module under `src/imovel/sources/` registered with `@register(...)`,
     using `SourceConfig`, `Capabilities`, `RawListing`, and `self.max_pages` / price bounds.
3. Respect repository scraper rules:
   - never raise for one bad listing; skip it and continue;
   - filter city semantics inside the scraper when the remote API returns neighboring cities;
   - declare honest `Capabilities` (server-side price/city/pagination) so the pipeline can
     decide what to re-check locally;
   - keep outbound requests behind the shared HTTP/browser/network-guard helpers.
4. Add a fixture under `tests/fixtures/` and a parsing test (typically
   `tests/test_sources_parsing.py`) asserting price, neighborhood, areas, bedrooms and photos.
   For platform modules, add focused tests for pagination, city filtering and malformed items.
5. Validate with `ruff check .` and `pytest -q`. Then run `imovel scrape -s <id>` (or the
   project’s test/local flow) and check `status=ok`, `kept > 0`, and plausible
   `skipped_out_of_range`. Only enable the source after the run and fixture test look right.
6. Check `/admin → Run` and `/admin → Listing` filters when validating a local deployment.

## Guardrails

- Do not edit `tests/fixtures/**` to make a failing parser pass; fix the parser or document why
  the captured markup changed.
- Keep portal/platform identifiers and external URLs unchanged.
- Never commit credentials, cookies, or captured personal data.
