"""The objects both parts of the app (sniffing and relaying) share, created once per process."""
import httpx

from .guard import HostGuard
from .redis.client import RedisClient
from .settings import get_settings

settings = get_settings()
guard = HostGuard()
redis_client = RedisClient(settings.redis_url, keep_records_for=settings.keep_records_for)
# The HTTP client to the CDNs: the relay streams through it, the resolver checks cached streams
# with it. Shared, so connections to a CDN get reused. Timeouts suit streaming (segments can be
# large); a request that should give up sooner passes its own timeout.
http = httpx.AsyncClient(
    follow_redirects=True,
    timeout=httpx.Timeout(20.0, read=60.0),
    limits=httpx.Limits(max_connections=100),
)
