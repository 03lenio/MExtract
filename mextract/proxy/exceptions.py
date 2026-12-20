"""Why the proxy can't relay a request. Each carries the HTTP status the route answers with."""


class RelayError(Exception):
    status = 500

    def __init__(self, detail: str, extra: dict | None = None):
        super().__init__(detail)
        self.extra = extra or {}  # more fields for the error body


class BadMode(RelayError):
    """The link's mode is neither pl nor raw."""
    status = 404


class LinkUnknown(RelayError):
    """No record for the link's id: it expired, was replaced, or never existed."""
    status = 410


class HostNotAllowed(RelayError):
    """The host isn't part of the stream, or the guard refused it (internal address, also after a redirect)."""
    status = 403


class UpstreamFailed(RelayError):
    """The CDN couldn't be reached (502), answered with an error (its status), or sent a playlist too large."""

    def __init__(self, status: int, detail: str, upstream: dict | None = None):
        super().__init__(detail, {"upstream": upstream} if upstream else None)
        self.status = status
