"""The app's configuration, from environment variables (see .env.example)."""
import os
from dataclasses import dataclass
from functools import cache
from urllib.parse import urlencode

from .config import env_set, require, setup_logging


@dataclass(frozen=True)
class Settings:
    redis_url: str
    api_key: str  # callers of POST /resolve send it as X-API-Key; required, since /resolve is public with the links
    public_url: str  # where browsers reach this app, e.g. https://media.example.com; goes into every src link
    allowed_origins: frozenset[str]  # sites allowed to play through the proxy (CORS); {"*"} = any
    browser_ws_url: str  # Browserless Firefox endpoint incl. token; empty = local Firefox
    max_concurrent: int  # sniffs at once
    sniff_timeout: float  # seconds per page
    keep_records_for: float  # seconds a record without a CDN expiry is kept after it was last found working


@cache
def get_settings() -> Settings:
    setup_logging()

    ws = os.getenv("BROWSER_WS_URL", "").strip()
    if ws and (token := os.getenv("BROWSERLESS_TOKEN", "").strip()):
        ws += ("&" if "?" in ws else "?") + urlencode({"token": token})

    return Settings(
        redis_url=require("REDIS_URL"),
        api_key=require("MEXTRACT_API_KEY"),
        public_url=require("PUBLIC_URL").rstrip("/"),
        allowed_origins=env_set("ALLOWED_ORIGINS") or frozenset({"*"}),
        browser_ws_url=ws,
        max_concurrent=int(os.getenv("MAX_CONCURRENT", "2")),
        sniff_timeout=float(os.getenv("SNIFF_TIMEOUT", "25")),
        keep_records_for=float(os.getenv("KEEP_RECORDS_DAYS", "30")) * 86400,
    )
