from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import Db, require
from app.schemas import UtcDateTime
from app.services import audit_service

router = APIRouter(prefix="/api/v1", tags=["audit"])


@router.get("/audit-events", dependencies=[Depends(require("audit"))])
def list_audit_events(
    db: Db,
    object_type: str | None = None,
    object_id: str | None = None,
    actor: str | None = None,
    change_ref: str | None = None,
    since: Annotated[UtcDateTime | None, Query(alias="from")] = None,
    until: Annotated[UtcDateTime | None, Query(alias="to")] = None,
    cursor: Annotated[int | None, Query(gt=0, description="next_cursor of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Newest first. `from` and `to` are inclusive."""
    return audit_service.list_events(
        db, object_type=object_type, object_id=object_id, actor=actor, change_ref=change_ref, since=since, until=until,
        cursor=cursor, limit=limit,
    )
