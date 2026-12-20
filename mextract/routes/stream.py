"""
GET/OPTIONS /s/{id}/{pl|raw}?u=...: the links /resolve hands out (u: the upstream URL, see common/links.py).
Only HTTP and CORS here; the relaying itself: proxy/relay.py.
"""
import logging

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from redis.exceptions import RedisError
from starlette.background import BackgroundTask

from ..common.links import LINK_ROUTE
from ..common.services import settings
from ..proxy.exceptions import RelayError
from ..proxy.models import Playlist
from ..proxy.relay import relay

log = logging.getLogger(__name__)
router = APIRouter()


# -- CORS: the player runs on another origin than this app ------------------------


def _cors(request: Request) -> dict[str, str]:
    origin = request.headers.get("origin", "")
    if "*" in settings.allowed_origins:
        allow = "*"
    elif origin.lower() in settings.allowed_origins:
        allow = origin
    else:
        return {}
    return {
        "access-control-allow-origin": allow,
        "access-control-expose-headers": "content-length, content-range, accept-ranges",
        "vary": "origin",
    }


def _error(request: Request, status: int, detail: str, **extra) -> JSONResponse:
    # Errors carry CORS headers too, so the player sees the status, not a
    # generic network error.
    return JSONResponse({"detail": detail, **extra}, status_code=status, headers=_cors(request))


@router.options(LINK_ROUTE, include_in_schema=False)
async def preflight(request: Request) -> Response:
    """The browser asks before a cross-origin request with a Range header whether it may send it."""
    headers = _cors(request)
    if headers:
        headers |= {
            "access-control-allow-methods": "GET",
            "access-control-allow-headers": "range",
            "access-control-max-age": "86400",
        }
    return Response(status_code=204, headers=headers)


@router.get(LINK_ROUTE, include_in_schema=False)
async def fetch(
    sid: str,
    mode: str,
    request: Request,
    # ?u= in the link: one letter, since every URL in a rewritten playlist carries it
    upstream_url: str = Query(alias="u"),
) -> Response:
    """Replay one request of the stream: a rewritten playlist, or the bytes of anything else."""
    try:
        result = await relay.fetch(sid, mode, upstream_url, request.headers.get("range"))
    except RelayError as e:
        return _error(request, e.status, str(e), **e.extra)
    except RedisError as e:
        log.error("redis: %s", e)
        return _error(request, 503, "stream store unavailable")

    if isinstance(result, Playlist):
        return Response(
            result.text,
            media_type="application/vnd.apple.mpegurl",
            # Live playlists change every few seconds.
            headers={"cache-control": "no-cache", **_cors(request)},
        )
    return StreamingResponse(
        result.body,
        status_code=result.status,
        headers={**result.headers, **_cors(request)},
        # Close the connection to the CDN once everything has been sent.
        background=BackgroundTask(result.close),
    )
