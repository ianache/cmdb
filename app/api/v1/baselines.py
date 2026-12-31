from fastapi import APIRouter

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import BaselineInput, Id
from app.services import baseline_service

router = APIRouter(prefix="/api/v1", tags=["baselines"])


@router.get("/baselines")
def list_baselines(db: Db):
    return baseline_service.list_baselines(db)


@router.post("/baselines", status_code=201)
def take_baseline(payload: BaselineInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: baseline_service.take(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/baselines", payload=payload.model_dump(mode="json"),
    )


@router.get("/baselines/{baseline_id}")
def get_baseline(baseline_id: int, db: Db):
    return baseline_service.get_baseline(db, baseline_id)


@router.get("/baselines/{baseline_id}/comparison")
def compare(baseline_id: int, db: Db, against: Id | None = None):
    """What changed since, up to another baseline or, without `against`, up to now."""
    return baseline_service.compare(db, baseline_id, against)
