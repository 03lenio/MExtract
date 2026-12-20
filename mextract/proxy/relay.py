"""
Replays one request of a stream to the player (its route: routes/stream.py).

The CDN usually wants the original page's Referer/cookies and doesn't send
CORS headers for your site, so the browser can't fetch the stream itself.
Every request goes through here instead, and each one is independent:

  1. look up the stream record (410 if it expired)
  2. check that upstream_url (?u= in the link) is on one of the stream's hosts
     (else 403: not an open proxy)
  3. fetch upstream_url from the CDN with the record's headers
  4. playlist: rewrite its URLs to point back here, allow the hosts in it
     anything else (segments, keys, MP4s): stream the bytes through

Link format: see common/links.py; record format: common/redis/store.py.
"""
import asyncio
import logging
import re
from urllib.parse import urlsplit

import httpx

from ..common.exceptions import HostRefused
from ..common.links import PLAYLIST, RAW, host_of
from ..common.redis.store import Record
from ..common.services import guard, http, redis_client
from .exceptions import BadMode, HostNotAllowed, LinkUnknown, UpstreamFailed
from .models import Passthrough, Playlist
from .playlist import HLS_TYPES, rewrite_playlist

log = logging.getLogger(__name__)


class Relay:
    async def fetch(self, sid: str, mode: str, upstream_url: str, range: str | None = None) -> Playlist | Passthrough:
        """
        Fetch upstream_url for the stream sid. range is the player's Range header, so seeking works.
        Raises a RelayError (see exceptions.py) if it can't, or RedisError if Redis is down.
        """
        if mode not in (PLAYLIST, RAW):
            raise BadMode("not found")
        record = await self._lookup(sid, upstream_url)
        resp = await self._upstream(record, upstream_url, range)
        ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if mode == PLAYLIST or ctype in HLS_TYPES or urlsplit(str(resp.url)).path.endswith(".m3u8"):
            return await self._playlist(record, resp)
        return self._passthrough(resp)

    async def _lookup(self, sid: str, upstream_url: str) -> Record:
        """The stream's record, if upstream_url may be fetched for it."""
        host = host_of(upstream_url)
        # Both at once: this runs for every segment the player fetches.
        record, allowed = await asyncio.gather(
            redis_client.get_record(sid), redis_client.host_allowed(sid, host),
        )
        if record is None:
            raise LinkUnknown("link expired or unknown, resolve the video again")
        if not allowed:
            raise HostNotAllowed(f"host {host!r} is not part of this stream")
        try:
            await guard.check(upstream_url)
        except HostRefused as e:
            raise HostNotAllowed(str(e)) from e
        return record

    async def _upstream(self, record: Record, upstream_url: str, range: str | None) -> httpx.Response:
        """Request upstream_url from the CDN with the record's headers. The response is open: its body isn't read yet."""
        # identity: the bytes are passed through as they are, so they must not come compressed.
        headers = {**record.headers, "accept-encoding": "identity"}
        if range:
            headers["range"] = range
        try:
            resp = await http.send(http.build_request("GET", upstream_url, headers=headers), stream=True)
        except httpx.HTTPError as e:
            raise UpstreamFailed(502, f"upstream error: {type(e).__name__}") from e

        # A redirect could lead to an internal host; check where we ended up.
        if str(resp.url) != upstream_url:
            try:
                await guard.check(str(resp.url))
            except HostRefused as e:
                await resp.aclose()
                raise HostNotAllowed(f"redirect refused: {e}") from e

        if resp.status_code >= 400:
            # Passed on to the player with a bit of the CDN's answer, so "the CDN said 403" is visible.
            body = await self._read_some(resp, 300)
            await resp.aclose()
            snippet = re.sub(r"\s+", " ", body.decode("utf-8", errors="replace"))
            log.warning("upstream %s for %s: %s", resp.status_code, upstream_url[:120], snippet[:120])
            raise UpstreamFailed(
                resp.status_code, f"upstream server returned {resp.status_code}",
                upstream={"server": resp.headers.get("server", "-"), "body": snippet},
            )
        return resp

    async def _playlist(self, record: Record, resp: httpx.Response, max_bytes: int = 8 * 1024 * 1024) -> Playlist:
        """Read and rewrite the playlist, and allow the hosts it points at for the stream."""
        body = await self._read_some(resp, max_bytes + 1)
        await resp.aclose()
        if len(body) > max_bytes:
            raise UpstreamFailed(502, "upstream playlist too large")
        text, hosts = rewrite_playlist(body.decode("utf-8", errors="replace"), str(resp.url))
        await redis_client.add_hosts(record, hosts)
        return Playlist(text)

    def _passthrough(self, resp: httpx.Response) -> Passthrough:
        """Hand the open response on, with only the headers the player needs."""
        passthrough_headers = (
            "content-type", "content-length", "content-range", "accept-ranges", "last-modified", "etag",
        )
        return Passthrough(
            body=resp.aiter_raw(),
            status=resp.status_code,
            headers={h: resp.headers[h] for h in passthrough_headers if h in resp.headers},
            close=resp.aclose,
        )

    @staticmethod
    async def _read_some(resp: httpx.Response, limit: int) -> bytes:
        """Read at most limit bytes of the body."""
        buf = bytearray()
        async for chunk in resp.aiter_raw():
            buf += chunk
            if len(buf) >= limit:
                break
        return bytes(buf[:limit])


relay = Relay()
