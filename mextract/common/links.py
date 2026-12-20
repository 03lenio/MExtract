"""
The format of proxy links, which the sniffer hands out and the proxy serves:

    {PUBLIC_URL}/s/{id}/pl?u={upstream url}    playlist: fetched and rewritten
    {PUBLIC_URL}/s/{id}/raw?u={upstream url}   anything else: streamed through

{id} is the record's id (see redis/store.py): holding it is what allows using the proxy.
Inside rewritten playlists the links are relative ("pl?u=...", "raw?u=..."),
and the player resolves them against the playlist's own /s/{id}/... URL.
"""
from urllib.parse import quote, urlsplit

PLAYLIST, RAW = "pl", "raw"
# The route the proxy serves these links on; mode is PLAYLIST or RAW.
LINK_ROUTE = "/s/{sid}/{mode}"


def link_path(sid: str, playlist: bool, url: str) -> str:
    """Absolute path, for the link /resolve hands out."""
    return f"/s/{sid}/{relative_link(playlist, url)}"


def relative_link(playlist: bool, url: str) -> str:
    """Relative to a playlist served from /s/{id}/..., for rewritten playlists."""
    return f"{PLAYLIST if playlist else RAW}?u={quote(url, safe='')}"


def host_of(url: str) -> str:
    """The url's host, lowercase; what the record's host list holds."""
    return (urlsplit(url).hostname or "").lower()
