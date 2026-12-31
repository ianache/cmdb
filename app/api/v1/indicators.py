from fastapi import APIRouter

from app.api.deps import Db
from app.schemas import IndicatorGroup
from app.services import indicator_service

router = APIRouter(prefix="/api/v1", tags=["indicators"])


@router.get("/indicators")
def get_indicators(db: Db, group_by: IndicatorGroup | None = None):
    """Of the CIs in ACTIVE and MAINTENANCE. `failing_cis` lists the ones that pull each indicator down."""
    return indicator_service.indicators(db, group_by)
