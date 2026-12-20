import asyncio
import base64
import logging
import time


from .exceptions import NoStreamFound
from ..common.settings import get_settings
from .models import Stream
from .trace import Trace
from .util import _short


from playwright.async_api import BrowserContext, Error as PlaywrightError, Page
from .browser import browser

log = logging.getLogger(__name__)


class Sniffer:
    """Sniffer is a class that manages the sniffing of pages and the resolution of links."""

    def __init__(
        self,
        url: str,
        trace: Trace | None = None,
    ):
        # same trick as Browser: start fetching the context now, await it when it's needed
        self._context_task = asyncio.create_task(browser.get_browser_fresh_context())
        self.timeout = get_settings().sniff_timeout  # seconds
        self.url = url
        self.trace = trace or Trace()
        self.current_page = None
        self.timeout_wait_for_hls = 5

    async def get_browser(self) -> BrowserContext:
        """Get a fresh browser context, waiting for the background task to finish."""
        return await self._context_task

    def set_page(self, page: Page):
        """Set the current page to sniff."""
        self.current_page = page


    def _attach_tracing(self) -> None:
        """
        Trace network events and page errors.
        Log each response as well as request failures, page errors and frame navigations.
        The trace is returned to the client if it asked for debug output.
        """
        def on_response(resp) -> None:
            """Log responses, but ignore images, fonts and stylesheets."""
            if resp.request.resource_type in ("image", "font", "stylesheet"):
                return
            ctype = resp.headers.get("content-type", "-").split(";")[0]
            self.trace.add("response", f"{resp.status} {resp.request.resource_type:<10} {ctype:<28} {resp.url}")

        self.current_page.on("response", on_response)
        self.current_page.on("requestfailed", lambda req: self.trace.add("FAILED", f"{req.failure} {req.resource_type} {_short(req.url)}"))
        self.current_page.on("pageerror", lambda exc: self.trace.add("pageerror", _short(str(exc), 300)))
        self.current_page.on("framenavigated", lambda f: self.trace.add("frame", _short(f.url)))

    async def sniff(self) -> Stream:
        context = await self.get_browser()
        # Everything after getting the context is inside try, so the finally below always closes it.
        try:
            self.trace.add("browser", f"firefox {context.browser.version}")
            page = await context.new_page()
            self.set_page(page)
            # Embeds like opening ad popups on the first click; close them.
            context.on(
                "page",
                lambda p: p is not page
                and (self.trace.add("popup", f"closed {p.url}"), asyncio.ensure_future(p.close())),
            )
            # Attach tracing to the page to log network events and errors.
            self._attach_tracing()


            hls: asyncio.Future[Stream] = asyncio.get_running_loop().create_future()
            videos: list[tuple[float, Stream]] = []

            async def on_response(resp) -> None:
                """Processes each response, classifying it as HLS or MP4 and storing it in the appropriate list."""
                kind = Stream.classify(resp.url, resp.headers.get("content-type", ""))
                # Only log and store the stream if it's a known kind (HLS or MP4) and the response is successful.
                if kind is None or resp.status >= 400:
                    return
                try:
                    raw = await resp.request.all_headers()
                except Exception:
                    raw = resp.request.headers
                self.trace.add("MATCH", f"{kind} {_short(resp.url)}")
                stream = Stream(resp.url, kind, Stream.replay_headers(raw))
                if kind == "hls" and not hls.done():
                    hls.set_result(stream)
                elif kind == "mp4":
                    videos.append((time.monotonic(), stream))

            # on response, classify the stream and store it in hls or videos
            page.on("response", on_response)

            try:
                await page.goto(self.url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
            except Exception as e:
                # Slow pages time out here but may still have started the player.
                self.trace.add("goto", f"did not finish cleanly: {_short(str(e).splitlines()[0], 200)}")
            # After we went to the the page, set up a listener for the response and the content has loaded,
            # try to start playback by clicking the play button or calling play() on all <video> elements.
            clicker = asyncio.create_task(self._start_playback())
            try:
                # After we tried to start playback, wait for either an HLS playlist or an MP4 stream to be detected.
                stream = await self._wait_for_stream(hls, videos)
            finally:
                clicker.cancel()
            if stream is None:
                raise NoStreamFound("no video stream seen (DRM, captcha, or the player needs interaction)")

            # Safety net ususally all required headers are already in the stream, but some players set cookies via
            # JS after the page loads. TODO: Review if this is really necessary.
            if "cookie" not in stream.headers and (cookies := await context.cookies([stream.url])):
                cookie = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
                stream = Stream(stream.url, stream.kind, {**stream.headers, "cookie": cookie})
            # Log the result and return the stream.
            self.trace.add("result", f"{stream.kind} {_short(stream.url)}")
            return stream
        finally:
            # If the caller asked for debug output, take a screenshot of the page and store it in the trace.
            # current_page is still None if new_page() itself failed.
            if self.trace.want_screenshot and self.current_page:
                try:
                    shot = await self.current_page.screenshot(type="jpeg", quality=60, timeout=5000)
                    self.trace.screenshot = base64.b64encode(shot).decode()
                except PlaywrightError as e:
                    self.trace.add("debug", f"screenshot failed: {e}")
            await context.close()

    async def _start_playback(self) -> None:
        """
        Attempt to start playback by clicking the play button or calling play() on all <video> elements.
        Players often load the stream only once play is pressed. Iframes
        appear late, so try a few rounds, escalating each time.
        """
        page = self.current_page
        PLAY_SELECTORS = (
            "button[aria-label*='play' i]",
            ".vjs-big-play-button",
            ".jw-icon-display",
            ".plyr__control--overlaid",
            "[class*='play' i][role='button']",
            "video",
        )

        PLAY_JS = """() => {
            let n = 0;
            for (const v of document.querySelectorAll('video')) {
                if (v.paused) { v.muted = true; v.play().catch(() => {}); n++; }
            }
            return n;
        }"""
        for round_ in range(4):
            for frame in page.frames:
                try:
                    if n := await frame.evaluate(PLAY_JS):
                        self.trace.add("play()", f"{n} paused <video> in {_short(frame.url, 80)}")
                except Exception:
                    pass  # frame detached
                for sel in PLAY_SELECTORS:
                    try:
                        # force: a transparent overlay over the button would
                        # otherwise fail Playwright's actionability check.
                        await frame.click(sel, timeout=800, force=True)
                        self.trace.add("click", f"{sel} in {_short(frame.url, 80)}")
                        break
                    except Exception:
                        continue
            if round_ == 1:
                viewport = browser.viewport
                await page.mouse.click(viewport["width"] / 2, viewport["height"] / 2)
                self.trace.add("click", "center of the page")
            await asyncio.sleep(2)

    async def _wait_for_stream(
        self, hls: asyncio.Future, videos: list[tuple[float, Stream]]
    ) -> Stream | None:
        """
        Wait for as long as self.timeout for either an HLS playlist or an MP4 stream to be detected.
        If an MP4 stream is detected first, wait for self.timeout_wait_for_hls seconds to see if an HLS playlist is detected before returning the MP4 stream.
        If an HLS playlist is detected first, return it immediately. If neither is detected within self.timeout seconds, return None.
        """
        deadline = time.monotonic() + self.timeout
        # Check every 0.25 seconds if either an HLS playlist or an MP4 stream has been detected.
        while time.monotonic() < deadline:
            if hls.done():
                return hls.result()
            # Usually MP4s are ads or preview clips, so wait a bit for an HLS playlist to show up before
            # returning the MP4 stream.
            # videos is a list of tuples where the first element is the time the MP4 stream was detected and the second element is the Stream object.
            # If the first MP4 stream in the list has been detected for longer than self.timeout_wait_for_hls seconds, return it.
            if videos and time.monotonic() - videos[0][0] > self.timeout_wait_for_hls:
                return videos[0][1]
            await asyncio.sleep(0.25)
        return hls.result() if hls.done() else (videos[0][1] if videos else None)
