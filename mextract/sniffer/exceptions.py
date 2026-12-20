"""Why a sniff can fail. The routes turn these into HTTP errors."""


class BrowserUnavailable(Exception):
    """No browser could be started or reached."""


class NoStreamFound(Exception):
    """The page loaded but no playable stream was seen."""
