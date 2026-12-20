"""Request and response bodies of the API, and what one sniff produces (its timeline: trace.py)."""
import re
from dataclasses import dataclass
from typing import ClassVar

from pydantic import BaseModel


# -- API bodies -----------------------------------------------------------------


class ResolveIn(BaseModel):
    url: str
    debug: bool = False  # sniff even if cached (replacing it); return the timeline and a screenshot


class ResolveOut(BaseModel):
    kind: str | None = None  # "hls" | "mp4"
    src: str | None = None  # proxy link to give the player
    upstream: str | None = None  # the stream's own URL (for direct playback, if the CDN allows it)
    error: str | None = None
    trace: list[str] | None = None
    screenshot: str | None = None  # base64 JPEG


# -- sniff results --------------------------------------------------------------


@dataclass(frozen=True)
class Stream:
    """A stream the player requested, with the headers to replay that request."""

    url: str
    kind: str  # "hls" | "mp4"
    headers: dict[str, str]

    HLS_RE: ClassVar = re.compile(r"\.m3u8(\?|$)", re.I)
    VIDEO_FILE_RE: ClassVar = re.compile(r"\.(mp4|webm)(\?|$)", re.I)
    SEGMENT_RE: ClassVar = re.compile(r"\.(ts|m4s|aac|vtt|key)(\?|$)", re.I)
    HLS_TYPES: ClassVar = {"application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl"}
    SEGMENT_TYPES: ClassVar = {"video/mp2t", "video/iso.segment"}

    # Not replayed upstream: connection-level headers, per-request caching/range
    # headers and HTTP/2 pseudo-headers. Everything else the player sent is kept,
    # since players often add custom headers (tokens etc.) the CDN checks.
    DROP_HEADERS: ClassVar = {
        "host", "connection", "content-length", "accept-encoding", "range", "if-range",
        "if-none-match", "if-modified-since",
    }

    @classmethod
    def classify(cls, url: str, content_type: str) -> str | None:
        """Classify a URL as HLS or MP4, or None if it's not a stream (or is a segment)."""
        ct = content_type.split(";")[0].strip().lower()
        if cls.SEGMENT_RE.search(url) or ct in cls.SEGMENT_TYPES:
            return None
        if cls.HLS_RE.search(url) or ct in cls.HLS_TYPES:
            return "hls"
        if cls.VIDEO_FILE_RE.search(url) or ct.startswith("video/"):
            return "mp4"
        return None

    @classmethod
    def replay_headers(cls, raw: dict[str, str]) -> dict[str, str]:
        """The request headers worth replaying, lowercased."""
        return {
            k.lower(): v for k, v in raw.items()
            if not k.startswith(":") and k.lower() not in cls.DROP_HEADERS
        }
