"""Health check route."""

from fastapi import APIRouter

from .. import __version__
from ..db import get_db
from ..models import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health():
    db = get_db()
    agents = db.execute("SELECT COUNT(*) as c FROM agents WHERE status = 'active'").fetchone()["c"]
    channels = db.execute("SELECT COUNT(*) as c FROM channels").fetchone()["c"]
    return HealthResponse(
        version=__version__,
        agents_registered=agents,
        channels_active=channels,
    )
