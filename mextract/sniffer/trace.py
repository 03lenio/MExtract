from dataclasses import dataclass, field
import logging
import time
from typing import ClassVar

log = logging.getLogger(__name__)


@dataclass
class Trace:
    """Timeline of one sniff. Always logged at DEBUG level; returned to the
    caller when it asks for debug output."""

    MAX_EVENTS: ClassVar = 500

    want_screenshot: bool = False
    events: list[str] = field(default_factory=list)
    screenshot: str | None = None  # base64 JPEG
    t0: float = field(default_factory=time.monotonic)

    def add(self, kind: str, msg: str) -> None:
        line = f"{time.monotonic() - self.t0:6.2f}s  {kind:<9} {msg}"
        log.debug(line)
        if len(self.events) < self.MAX_EVENTS:
            self.events.append(line)
    