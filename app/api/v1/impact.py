from fastapi import APIRouter

from app.api.deps import Db
from app.services.impact_service import analyze_ci_impact

router = APIRouter(prefix="/api/v1", tags=["impact"])


@router.get("/impact/cis/{ci_id}")
def get_ci_impact(ci_id: int, db: Db, as_of: str | None = None, max_depth: int = 5):
    return analyze_ci_impact(db, ci_id=ci_id, as_of=as_of, max_depth=max_depth)
