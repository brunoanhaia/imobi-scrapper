"""Headless browser transport for portals that block plain HTTP (WAF/TLS fingerprinting)."""
# One Chromium instance is reused for the whole source run; navigation is throttled with the
# same per-host rhythm as the HTTP client, so browser sources are not more aggressive than APIs.

from __future__ import annotations

import logging
from types import TracebackType

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Route,
    sync_playwright,
)
from playwright.sync_api import (
    Error as PlaywrightError,
)

from .config import Settings
from .http import HttpError, Throttle
from .netguard import OutboundURLRejected, validate_outbound_url

logger = logging.getLogger(__name__)

DEFAULT_WAIT_MS = 1500
# Cards come from the DOM; downloading images, media and fonts only burns CPU in the container.
BLOCKED_RESOURCE_TYPES = frozenset({"image", "media", "font"})
# Cap the HTML we read back from the browser; a listing page larger than this is either
# a mistake or an attempted resource exhaustion. The value mirrors the HTTP detail cap.
BROWSER_MAX_BYTES = 5 * 1024 * 1024


def _block_heavy_assets(route: Route) -> None:
    """Abort image, media and font downloads that are useless for DOM scraping."""
    if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
        route.abort()
    else:
        route.continue_()


class BrowserClient:
    # Sandbox availability is a host-kernel property; after the first failure, later launches
    # in this process can skip the doomed attempt (and the repeated warning).
    _sandbox_unavailable = False

    def __init__(self, settings: Settings) -> None:
        """Store the settings and postpone the Chromium launch."""
        self.settings = settings
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._throttle = Throttle(settings.rate_limit_seconds)
        self.requests = 0
        self.failed = 0

    def __enter__(self) -> BrowserClient:
        """Launch Chromium and return the client for ``with`` blocks."""
        self._playwright = sync_playwright().start()
        args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-gpu",
            "--disable-dev-shm-usage",
        ]
        try:
            # Playwright adds ``--no-sandbox`` unless ``chromium_sandbox`` is explicit.
            if self.settings.browser_no_sandbox or BrowserClient._sandbox_unavailable:
                self._browser = self._launch(args, sandbox=False)
            else:
                try:
                    self._browser = self._launch(args, sandbox=True)
                except PlaywrightError as error:
                    if "sandbox" not in str(error).lower():
                        raise
                    BrowserClient._sandbox_unavailable = True
                    logger.warning(
                        "Chromium sandbox is unavailable in this container; retrying without it"
                    )
                    self._browser = self._launch(args, sandbox=False)
            self._new_context()
        except BaseException:
            # A failed launch/context setup must not leak the driver or a half-open browser.
            self.__exit__(None, None, None)
            raise
        return self

    def _launch(self, args: list[str], *, sandbox: bool) -> Browser:
        """Launch Chromium, optionally asking Playwright for its sandbox."""
        return self._playwright.chromium.launch(  # type: ignore[union-attr]
            headless=True, args=args, chromium_sandbox=sandbox
        )

    def _new_context(self) -> None:
        """Fresh cookies/profile. WAF-protected portals 403 on a reused session."""
        # Close any existing context/page before creating a new one
        if self._page is not None:
            try:
                self._page.close()
            except Exception:  # noqa: BLE001
                logger.debug("error closing browser page", exc_info=True)
            self._page = None
        if self._context is not None:
            try:
                self._context.close()
            except Exception:  # noqa: BLE001 - context may already be gone
                logger.debug("error closing browser context", exc_info=True)
        self._context = self._browser.new_context(  # type: ignore[union-attr]
            user_agent=self.settings.user_agent,
            locale="pt-BR",
            timezone_id=self.settings.tz,
            viewport={"width": 1366, "height": 900},
        )
        self._context.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
        )
        self._context.route("**/*", self._guard_request)
        self._page = self._context.new_page()

    def _guard_request(self, route: Route) -> None:
        """Block heavy assets and any subresource aimed at private/reserved space."""
        if route.request.resource_type in BLOCKED_RESOURCE_TYPES:
            route.abort()
            return
        url = route.request.url
        if url.startswith(("data:", "about:", "blob:")):
            route.continue_()
            return
        try:
            validate_outbound_url(url)
        except OutboundURLRejected:
            logger.warning("blocked browser request to a non-public address")
            route.abort()
            return
        route.continue_()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the page, the context, the browser and Playwright itself."""
        # Close in reverse order: page -> context -> browser -> playwright
        if self._page is not None:
            try:
                self._page.close()
            except Exception:  # noqa: BLE001
                logger.debug("error closing browser page", exc_info=True)
            self._page = None
        if self._context is not None:
            try:
                self._context.close()
            except Exception:  # noqa: BLE001 - closing must never mask the real error
                logger.debug("error closing browser context", exc_info=True)
            self._context = None
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:  # noqa: BLE001
                logger.debug("error closing browser", exc_info=True)
            self._browser = None
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:  # noqa: BLE001
                logger.debug("error stopping playwright", exc_info=True)
            self._playwright = None

    def html(
        self,
        url: str,
        wait_for: str | None = None,
        wait_ms: int | None = None,
        fresh: bool = False,
    ) -> str:
        """Navigate to ``url`` and return the rendered HTML; ``fresh`` renews the context."""
        # VivaReal, ZAP and Imovelweb return 403 when asked for a second page in the same
        # session, even though the same URL loads fine from a clean context.
        if self._page is None:
            raise RuntimeError("BrowserClient must be used as a context manager")
        try:
            validate_outbound_url(url)
        except OutboundURLRejected as error:
            raise HttpError(f"browser navigation blocked for {url}: {error}") from error

        if fresh:
            self._new_context()

        self._throttle.wait(url)
        self.requests += 1
        try:
            response = self._page.goto(
                url, wait_until="domcontentloaded", timeout=self.settings.request_timeout * 1000
            )
            if response is not None and response.status >= 400:
                self.failed += 1
                raise HttpError(
                    f"GET {url} -> HTTP {response.status}", status=response.status
                )

            if wait_for:
                try:
                    self._page.wait_for_selector(wait_for, timeout=15000)
                except Exception:  # noqa: BLE001 - page may simply have no results
                    logger.debug("selector %s not found at %s", wait_for, url)
            self._page.wait_for_timeout(
                wait_ms
                if wait_ms is not None
                else getattr(self.settings, "browser_settle_ms", DEFAULT_WAIT_MS)
            )
            html = self._page.content()
            if len(html.encode("utf-8")) > BROWSER_MAX_BYTES:
                self.failed += 1
                raise HttpError(f"browser response exceeds {BROWSER_MAX_BYTES} bytes for {url}")
            return html
        except HttpError:
            raise
        except Exception as exc:  # noqa: BLE001 - surface as HttpError for the pipeline
            self.failed += 1
            raise HttpError(f"browser navigation failed for {url}: {exc}") from exc
