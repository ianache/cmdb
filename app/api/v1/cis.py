from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import (
    CiFilters,
    CiInput,
    CiPatch,
    CloseResponsibleRequest,
    ResponsibleInput,
    ResponsibleRole,
    UtcDateTime,
)
from app.services import ci_service, party_service

router = APIRouter(prefix="/api/v1", tags=["cis"])

AsOf = Annotated[UtcDateTime | None, Query(description="How it was at this time; now if missing")]


@router.get("/cis")
def search_cis(filters: Annotated[CiFilters, Query()], db: Db):
    return ci_service.search_cis(db, filters)


@router.post("/cis", status_code=201)
def create_ci(payload: CiInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: ci_service.create_ci(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/cis", payload=payload.model_dump(mode="json"),
    )


@router.get("/cis/{ci_id}")
def get_ci(ci_id: int, db: Db, as_of: AsOf = None):
    return ci_service.get_ci(db, ci_id, as_of)


@router.patch("/cis/{ci_id}")
def update_ci(ci_id: int, payload: CiPatch, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: ci_service.update_ci(s, ci_id, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/cis/{ci_id}", payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.get("/cis/{ci_id}/information")
def get_information(ci_id: int, db: Db):
    """The data it handles now."""
    return ci_service.information(db, ci_id)


@router.get("/cis/{ci_id}/history")
def get_history(
    ci_id: int,
    db: Db,
    cursor: Annotated[int | None, Query(gt=0, description="next_cursor of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Newest first."""
    return ci_service.history(db, ci_id, cursor, limit)


@router.get("/cis/{ci_id}/responsibles")
def get_responsibles(ci_id: int, db: Db, as_of: AsOf = None):
    return party_service.responsibles(db, ci_id, as_of)


@router.post("/cis/{ci_id}/responsibles", status_code=201)
def assign_responsible(ci_id: int, payload: ResponsibleInput, context: Editor, key: OptionalKey = None):
    """Takes the role from whoever has it."""
    return idempotent_write(
        lambda s: party_service.assign(s, ci_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/cis/{ci_id}/responsibles",
        payload=payload.model_dump(mode="json"),
    )


@router.post("/cis/{ci_id}/responsibles/{role}/close")
def close_responsible(
    ci_id: int, role: ResponsibleRole, payload: CloseResponsibleRequest, context: Editor, key: OptionalKey = None
):
    return idempotent_write(
        lambda s: party_service.close(s, ci_id, role, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/cis/{ci_id}/responsibles/{role}/close",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
