"""
All routes of the app, in one router. Routes only deal with HTTP; the work is done in sniffer/ and proxy/.

    resolve.py    POST /resolve        turn a video page URL into a proxy link (sniffer)
    stream.py     GET/OPTIONS /s/...   replay the stream behind that link (proxy)
    general.py    GET /healthz
"""
from fastapi import APIRouter

from . import general, resolve, stream

router = APIRouter()
router.include_router(resolve.router)
router.include_router(stream.router)
router.include_router(general.router)
