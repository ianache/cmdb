from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import FindingFilters, FindingsInput
from app.services import finding_service

router = APIRouter(prefix="/api/v1", tags=["findings"])


@router.get("/findings")
def search_findings(filters: Annotated[FindingFilters, Query()], db: Db):
    return finding_service.search(db, filters)


@router.post("/sources/{code}/findings")
def report_findings(code: str, payload: FindingsInput, context: Editor, key: OptionalKey = None):
    """All the items or none. A finding that is already there takes what the source says now."""
    return idempotent_write(
        lambda s: finding_service.report(s, code, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/sources/{code}/findings",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
