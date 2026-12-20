"""What Relay.fetch hands back to the route: a rewritten playlist, or a response to pass through."""
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass


@dataclass
class Playlist:
    """A playlist, rewritten to point back at the proxy."""
    text: str


@dataclass
class Passthrough:
    """Anything else: the CDN's response, to be streamed to the player as it comes."""
    body: AsyncIterator[bytes]
    status: int
    headers: dict[str, str]
    close: Callable[[], Awaitable[None]]  # call once the body has been sent
