"""
HLS playlist rewriting: every URL in a playlist is pointed back at the proxy,
so the player fetches everything through it.
"""
import re
from urllib.parse import urljoin, urlsplit

from ..common.links import host_of, relative_link

HLS_TYPES = {
    "application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl",
}
# URI attributes in tag lines. The lookbehind keeps names that merely end in
# "URI" from matching; X-ASSET-URI (HLS interstitials) points at a playlist.
URI_ATTR_RE = re.compile(r'(?<![\w-])(URI|X-ASSET-URI)="([^"]*)"')
# Tags whose URI attribute points at another playlist (not a segment or key).
# The colon keeps #EXT-X-MEDIA-SEQUENCE from matching #EXT-X-MEDIA.
PLAYLIST_URI_TAGS = ("#EXT-X-MEDIA:", "#EXT-X-I-FRAME-STREAM-INF:", "#EXT-X-RENDITION-REPORT:")


def rewrite_playlist(text: str, base_url: str) -> tuple[str, set[str]]:
    """Point every URL in an HLS playlist back at the proxy. Also returns the
    hosts those URLs are on, which the proxy then allows for the stream."""
    hosts: set[str] = set()

    def proxied(uri: str, playlist: bool) -> str:
        absolute = urljoin(base_url, uri.strip())
        if urlsplit(absolute).scheme not in ("http", "https"):
            return uri  # data:, skd:// (FairPlay) etc. stay as they are
        if host := host_of(absolute):
            hosts.add(host)
        return relative_link(playlist, absolute)

    out = []
    next_is_playlist = False
    # A BOM is not allowed in playlists, but some servers send one anyway;
    # left in, it would make "#EXTM3U" look like a URL line.
    for line in text.removeprefix("﻿").splitlines():
        stripped = line.strip()
        if not stripped:
            out.append(line)
        elif stripped.startswith("#"):
            if stripped.startswith("#EXT-X-STREAM-INF"):
                next_is_playlist = True  # the next URL line is a variant playlist
            is_pl = stripped.startswith(PLAYLIST_URI_TAGS)
            out.append(URI_ATTR_RE.sub(
                lambda m: f'{m[1]}="{proxied(m[2], is_pl or m[1] == "X-ASSET-URI")}"', line
            ))
        else:
            out.append(proxied(stripped, next_is_playlist))
            next_is_playlist = False
    return "\n".join(out) + "\n", hosts
