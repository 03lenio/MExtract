"""Helpers for reading configuration from environment variables."""
import logging
import os


def setup_logging() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())


def require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set (see .env.example)")
    return value


def env_set(name: str) -> frozenset[str]:
    """A comma-separated variable as a set of lowercase entries."""
    return frozenset(x.strip().lower() for x in os.getenv(name, "").split(",") if x.strip())
