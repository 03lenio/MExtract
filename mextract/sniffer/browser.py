import asyncio

from playwright.async_api import Browser as PWBrowser, BrowserContext, Error as PlaywrightError, Playwright, async_playwright

from .exceptions import BrowserUnavailable

from ..common.settings import get_settings

class Browser:

    def __init__(self):
        self._pw: Playwright | None = None
        self.ws_url = None
        self.source = None
        self.instance: PWBrowser | None = None
        self.viewport = {"width": 1280, "height": 720}
        self.browserless_timeout = 15_000  # timeout for connecting to browserless in milliseconds
        # The task running prepare(). Not started here: Browser() is created when this file is
        # imported, before an event loop runs. start() (app startup) or the first sniff starts it.
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        """Start preparing the browser in the background. Needs a running event loop."""
        if self._task is None:
            self._task = asyncio.create_task(self.prepare())

    async def prepare(self) -> None:
        settings = get_settings()
        self.ws_url = settings.browser_ws_url if settings else None
        self.source = "browserless" if self.ws_url else "local"
        # When restarting after the browser died, get rid of what's left of the old one first.
        await self._stop_playwright()
        try:
            self._pw = await async_playwright().start()
            if self.source == "browserless":
                self.instance = await self._pw.firefox.connect(self.ws_url, timeout=self.browserless_timeout)
            else:
                self.instance = await self._pw.firefox.launch(headless=True)
        except Exception as e:
            await self._stop_playwright()
            raise BrowserUnavailable(f"cannot start Firefox ({self.source}): {e}") from e

    async def get_browser_fresh_context(self) -> BrowserContext:
        await self._ready()  # wait until prepare() is done; raises BrowserUnavailable if it failed
        if self.instance:
            return await self.instance.new_context(viewport=self.viewport)
        else:
            raise BrowserUnavailable(f"cannot start Firefox ({self.source}): instance is None")

    async def _ready(self) -> None:
        """
        Wait for the browser to be prepared. If it never came up, or has died since
        (Browserless restarted, connection dropped, Firefox crashed), prepare it again.
        """
        self.start()
        task = self._task
        try:
            await task
            if self.instance and self.instance.is_connected():
                return
        except BrowserUnavailable:
            pass
        # Several sniffs can notice at the same time; only the first one starts a new attempt,
        # the others see that self._task has changed and wait for that same attempt.
        if self._task is task:
            self._task = asyncio.create_task(self.prepare())
        await self._task

    async def _stop_playwright(self) -> None:
        """Stop Playwright, which also ends the connection to the browser (or the local Firefox)."""
        self.instance = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    async def close(self) -> None:
        """Close the browser on app shutdown."""
        if self.instance:
            try:
                await self.instance.close()
            except PlaywrightError:
                pass  # already disconnected
        await self._stop_playwright()


# The one browser of the app; every sniff gets a fresh context from it.
browser = Browser()
