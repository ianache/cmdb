from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CatalogAdmin, Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import ChangePolicyInput, Id, RegularizeRequest
from app.services import change_service

router = APIRouter(prefix="/api/v1", tags=["changes"])


@router.get("/change-policy")
def get_change_policy(db: Db):
    """Which CIs only change with a change reference."""
    return {"rules": change_service.policy(db)}


@router.patch("/change-policy")
def update_change_policy(payload: ChangePolicyInput, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: change_service.update_policy(s, payload),
        context=context, key=key, endpoint="PATCH:/api/v1/change-policy", payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.get("/emergency-changes")
def list_emergency_changes(
    db: Db,
    pending: bool | None = None,
    cursor: Annotated[Id | None, Query(description="next_cursor of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Newest first. `pending` are the ones nobody has given a change reference yet."""
    return change_service.emergencies(db, pending, cursor, limit)


@router.post("/emergency-changes/{emergency_id}/regularize")
def regularize(emergency_id: int, payload: RegularizeRequest, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: change_service.regularize(s, emergency_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/emergency-changes/{emergency_id}/regularize",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
