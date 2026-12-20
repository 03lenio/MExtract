"""POST /resolve: turn a video page URL into a proxy link."""
import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException
from redis.exceptions import RedisError

from ..common.exceptions import HostRefused
from ..common.links import link_path
from ..common.redis.store import Record
from ..common.services import guard, settings
from ..sniffer.exceptions import BrowserUnavailable, NoStreamFound
from ..sniffer.models import ResolveIn, ResolveOut
from ..sniffer.resolver import resolver
from ..sniffer.trace import Trace

log = logging.getLogger(__name__)
router = APIRouter()


def require_key(x_api_key: str = Header(default="")) -> None:
    if not hmac.compare_digest(x_api_key.encode(), settings.api_key.encode()):
        raise HTTPException(401, "invalid API key")


async def check_url(url: str) -> None:
    """Refuse pages on the internal network (see common/guard.py)."""
    try:
        await guard.check(url)
    except HostRefused as e:
        raise HTTPException(403, str(e)) from e


def to_out(record: Record) -> ResolveOut:
    """Convert a Record to a ResolveOut, which is returned to the client."""
    src = settings.public_url + link_path(record.id, record.kind == "hls", record.url)
    return ResolveOut(kind=record.kind, src=src, upstream=record.url)


@router.post("/resolve", response_model=ResolveOut, response_model_exclude_none=True,
             dependencies=[Depends(require_key)])
async def resolve(body: ResolveIn) -> ResolveOut:
    """Turn a video page URL into a proxy link."""
    url = body.url.strip()
    # check if url is not pointing to an internal host
    """This will prolly never be a problem, but just in case, we check the URL before doing anything else."""
    await check_url(url)
    try:
        if body.debug:
            """ In case the client wants to figure out why a page didn't resolve,
                we return the trace and screenshot of the page at the time of resolution
                along with the record (if any).
            """
            trace = Trace(want_screenshot=True)
            out = ResolveOut()
            try:
                out = to_out(await resolver.resolve(url, trace))
            except NoStreamFound as e:
                # still return the trace, it shows why nothing was found
                out.error = str(e)
            out.trace, out.screenshot = trace.events, trace.screenshot
            return out
        # otherwise, just resolve the page and return the record
        return to_out(await resolver.resolve(url))
    except NoStreamFound as e:
        raise HTTPException(422, str(e)) from e
    except BrowserUnavailable as e:
        raise HTTPException(503, str(e)) from e
    except RedisError as e:
        log.error("redis: %s", e)
        raise HTTPException(503, "stream store unavailable") from e
