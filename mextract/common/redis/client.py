"""The Redis client: the reads and writes of stream records (format: store.py). The one instance: common/services.py."""
from redis.asyncio import Redis

from ..links import host_of
from .store import Record, hosts_key, page_key, stream_key


class RedisClient:
    def __init__(self, url: str, keep_records_for: float):
        # Connects on first use, so creating it at import time needs no event loop.
        self.redis = Redis.from_url(url, decode_responses=True)
        self.keep_records_for = keep_records_for  # see Record.expires_at

    async def get_record(self, sid: str) -> Record | None:
        """The record with this id, or None if there is none (expired, replaced, or never existed)."""
        return Record.from_redis(sid, await self.redis.hgetall(stream_key(sid)))

    async def get_record_from_url(self, url: str) -> Record | None:
        """The latest record resolved for this page url, if any."""
        sid = await self.redis.get(page_key(url))
        return await self.get_record(sid) if sid else None

    async def save_record(self, record: Record) -> None:
        """
        Store the record and point its url at it. Also called when a cached record is found
        still working, which pushes its expiry out again (unless the CDN set one).
        """
        at = record.expires_at(self.keep_records_for)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(stream_key(record.id), mapping=record.to_redis())
            pipe.sadd(hosts_key(record.id), host_of(record.url))
            # Points the url at this record, so a new sniff (or a debug one) replaces the cached record.
            # get=True: also returns the id it pointed at before.
            pipe.set(page_key(record.page), record.id, get=True)
            for key in (stream_key(record.id), hosts_key(record.id), page_key(record.page)):
                pipe.expireat(key, at)
            old_id = (await pipe.execute())[2]
        # A new sniff replaced an older record for this url: it stopped working (or was the
        # wrong stream, if a debug sniff replaced it), so delete it.
        if old_id and old_id != record.id:
            await self.redis.delete(stream_key(old_id), hosts_key(old_id))

    async def host_allowed(self, sid: str, host: str) -> bool:
        """Whether the proxy may fetch from this host for the stream."""
        return bool(await self.redis.sismember(hosts_key(sid), host))

    async def add_hosts(self, record: Record, hosts: set[str]) -> None:
        """Add the hosts a rewritten playlist points at to the stream's host list."""
        if not hosts:
            return
        key = hosts_key(record.id)
        async with self.redis.pipeline(transaction=False) as pipe:
            pipe.sadd(key, *hosts)
            # NX: give the set an expiry only if it has none (it was just recreated);
            # save_record sets and extends it together with the record.
            pipe.expireat(key, record.expires_at(self.keep_records_for), nx=True)
            await pipe.execute()

    async def close(self) -> None:
        await self.redis.aclose()
