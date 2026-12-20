"""
What the sniffer and the proxy agree on: the stream records in Redis (the
format of the links to them: common/links.py). The sniffer (resolver) writes
records; the proxy reads them and only adds to a record's host list.

Keys, expiring together (see Record.expires_at): at the expiry the CDN wrote
into the stream URL, otherwise KEEP_RECORDS_DAYS after the record was last
saved. A record replaced by a new sniff of the same page is deleted.

    stream:{id}          hash    the request to replay: url, kind, headers, ...
    stream:{id}:hosts    set     hosts the proxy may fetch from for this stream
    page:{sha256(url)}   string  id of the latest stream resolved for a page

{id} is random and unguessable: holding it is what allows using the proxy.
The host list keeps that use to the stream's own CDN. It starts with the
playlist's host; the proxy adds the hosts it finds in the playlists it
rewrites, since segments and keys often live on other hosts.
"""
import hashlib
import json
import secrets
import time
from dataclasses import dataclass


def stream_key(sid: str) -> str:
    return f"stream:{sid}"


def hosts_key(sid: str) -> str:
    return f"stream:{sid}:hosts"


def page_key(page_url: str) -> str:
    return "page:" + hashlib.sha256(page_url.encode()).hexdigest()


def new_id() -> str:
    return secrets.token_urlsafe(16)  # 128 random bits


@dataclass
class Record:
    """Represent an entry of the CDNs url to a certain stream, with the request headers to replay it"""
    id: str
    url: str  # the playlist (or MP4) the sniffer caught
    kind: str  # "hls" | "mp4"
    headers: dict[str, str]  # request headers to replay, cookies included
    page: str  # the page it was resolved from
    created: float  # unix time of the sniff
    checked: float  # unix time the url last answered with these headers
    hard_expires: float | None  # expiry the CDN wrote into the url, if any; the record expires with it

    def expires_at(self, keep_for: float) -> int:
        """
        Unix time the record's keys expire: the CDN's own expiry if it wrote one into the url
        (the stream is dead after that anyway), otherwise keep_for seconds from now
        (settings.keep_records_for).
        """
        return int(self.hard_expires) if self.hard_expires else int(time.time() + keep_for)

    def to_redis(self) -> dict[str, str]:
        return {
            "url": self.url,
            "kind": self.kind,
            "headers": json.dumps(self.headers, separators=(",", ":")),
            "page": self.page,
            "created": str(self.created),
            "checked": str(self.checked),
            "hard_expires": "" if self.hard_expires is None else str(self.hard_expires),
        }

    @classmethod
    def from_redis(cls, sid: str, data: dict[str, str]) -> "Record | None":
        if not data:
            return None
        try:
            return cls(
                id=sid,
                url=data["url"],
                kind=data["kind"],
                headers=json.loads(data["headers"]),
                page=data["page"],
                created=float(data["created"]),
                checked=float(data["checked"]),
                hard_expires=float(data["hard_expires"]) if data["hard_expires"] else None,
            )
        except (KeyError, ValueError):
            return None
