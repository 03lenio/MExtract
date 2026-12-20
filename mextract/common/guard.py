"""
Refuse hosts that resolve to private, loopback or link-local addresses, so
neither the browser nor the proxy can be pointed at the internal network
(SSRF), e.g. through a crafted playlist or a redirect.
"""
import asyncio
import ipaddress
import time
from urllib.parse import urlsplit

from .exceptions import HostRefused


class HostGuard:
    def __init__(self, ttl: float = 300):
        self._ttl = ttl
        self._cache: dict[str, tuple[float, bool]] = {}

    async def check(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise HostRefused("only http(s) URLs are allowed")
        host = parts.hostname
        hit = self._cache.get(host)
        if hit and hit[0] > time.monotonic():
            ok = hit[1]
        else:
            ok = await self._is_public(host)
            self._cache[host] = (time.monotonic() + self._ttl, ok)
        if not ok:
            raise HostRefused(f"host {host!r} is not a public address")

    @staticmethod
    async def _is_public(host: str) -> bool:
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, None)
        except OSError:
            return False
        return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)
