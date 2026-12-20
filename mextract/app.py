"""
The app: one FastAPI app with both parts.

    routes/    the HTTP side: POST /resolve, GET /s/{id}/..., GET /healthz
    sniffer/   turns a video page URL into a stream record
    proxy/     replays the stream behind a link to the player
    common/    what both use: settings, Redis client, link format, guard

Run with `uvicorn mextract.app:app`.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .common.services import http, redis_client
from .routes import router
from .sniffer.browser import browser


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Before the first request: start the shared browser in the background (each sniff gets a fresh context).
    browser.start()
    try:
        yield  # the app serves requests while we're paused here
    finally:
        # On shutdown: close the browser, stop Playwright and its driver process, close connections.
        await browser.close()
        await http.aclose()
        await redis_client.close()


app = FastAPI(title="MExtract", lifespan=lifespan)
app.include_router(router)
