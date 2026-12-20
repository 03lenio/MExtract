"""Routes that aren't about videos."""
from fastapi import APIRouter

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict:
    """For Docker's HEALTHCHECK and load balancers: answers if the process is up."""
    return {"ok": True}
