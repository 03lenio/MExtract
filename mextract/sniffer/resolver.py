"""
Turns page URLs into stream records, sniffing only when needed.

    resolve(url)
      cached record for the url?
        checked less than a minute ago            → use it
        CDN's own expiry less than 10 min away    → sniff again
        playlist still answers with its headers   → use it
        otherwise                                 → sniff again
      none                                        → sniff, store

    resolve(url, trace)   debug: always sniff, record the timeline (and a
                          screenshot) in the trace, replace the cached record

Records expire with the expiry the CDN wrote into the stream URL, if there is
one, otherwise 30 days after they were last found working. A record replaced
by a new sniff of the same url is deleted.

Sniffs are limited to MAX_CONCURRENT at a time, and identical requests that
arrive at the same time share one sniff.
"""
import asyncio
import logging
import re
import time
from urllib.parse import unquote, urlsplit

import httpx

from ..common.exceptions import HostRefused
from ..common.services import guard, http, redis_client, settings
from ..common.redis.store import Record, new_id
from .sniffer import Sniffer
from .trace import Trace

log = logging.getLogger(__name__)


class Resolver:
    def __init__(self, *, max_concurrent: int):
        self._sem = asyncio.Semaphore(max_concurrent)
        # url → the sniff running for it; everyone resolving that url waits for the same one
        self._sniffs: dict[str, asyncio.Task[Record]] = {}

    async def resolve(self, url: str, trace: Trace | None = None) -> Record:
        """
        Return a working stream record for the url, sniffing only when needed.
        With a trace (debug), always sniff: skip the cache and any sniff already running for the url,
        record the timeline (and a screenshot, if the trace wants one) in it, and replace the cached record.
        That is also the way to fix a record that answers but is the wrong stream (an ad, a trailer).
        """
        if trace is not None:
            return await self._sniff(url, trace)
        record = await self._cached(url)
        if record and await self._still_works(record):
            return record
        task = self._sniffs.get(url)
        if task is None:
            task = asyncio.create_task(self._sniff(url, Trace()))
            self._sniffs[url] = task
            task.add_done_callback(lambda _: self._sniffs.pop(url, None))
        # shield: one caller disconnecting must not cancel the others' sniff.
        return await asyncio.shield(task)

    @staticmethod
    def url_expiry(url: str) -> float | None:
        """Check for all expiry parameters in the URL and return the earliest one, if any."""
        # Query parameters CDNs use for the expiry of signed URLs
        expiry_re = re.compile(r"(?:^|[?&~;,=])(?:exp|expires|expiry|expire|validto|e)=(\d{10})(?!\d)", re.I)
        now = time.time()
        query = unquote(urlsplit(url).query)
        times = [int(m[1]) for m in expiry_re.finditer(query)]
        times = [t for t in times if now < t < now + 365 * 86400]
        return float(min(times)) if times else None

    # -- cache --------------------------------------------------------------------

    async def _cached(self, url: str) -> Record | None:
        return await redis_client.get_record_from_url(url)

    async def _still_works(self, record: Record, recheck_after: float = 60, expiry_margin: float = 600) -> bool:
        """
        recheck_after: seconds; a record checked this recently is used without checking again.
        expiry_margin: seconds; some CDNs write an expiry into the stream URL (see url_expiry).
        A record whose URL expires within this margin isn't handed out again (playback would
        stop soon); the url is sniffed again for a fresh one.
        """
        now = time.time()
        if record.hard_expires and record.hard_expires - now < expiry_margin:
            log.info("cached stream for %s: CDN expiry is close, sniffing again", record.page)
            return False
        if now - record.checked < recheck_after:
            return True
        if not await self._answers(record):
            log.info("cached stream for %s no longer answers, sniffing again", record.page)
            return False
        record.checked = now
        await redis_client.save_record(record)
        return True

    async def _answers(self, record: Record, timeout: float = 10) -> bool:
        """
        Whether the CDN still serves the stream with the stored headers.
        timeout: seconds; shorter than the shared client's, a resolve shouldn't wait long on a dead CDN.
        """
        try:
            await guard.check(record.url)
            headers = {**record.headers, "accept-encoding": "identity"}
            async with http.stream("GET", record.url, headers=headers, timeout=timeout) as resp:
                if str(resp.url) != record.url:
                    await guard.check(str(resp.url))
                return resp.status_code < 400
        except (httpx.HTTPError, HostRefused):
            return False

    # -- sniffing -----------------------------------------------------------------

    async def _sniff(self, url: str, trace: Trace) -> Record:
        async with self._sem:
            stream = await Sniffer(url, trace).sniff()
        now = time.time()
        record = Record(
            id=new_id(), url=stream.url, kind=stream.kind, headers=stream.headers, page=url,
            created=now, checked=now, hard_expires=self.url_expiry(stream.url),
        )
        await redis_client.save_record(record)
        return record


resolver = Resolver(max_concurrent=settings.max_concurrent)
