"""Exceptions both services use."""


class HostRefused(Exception):
    """The URL isn't http(s), or its host is not a public address (see guard.py)."""
