from uuid import UUID

from fastapi import APIRouter

from app.api.deps import Db, Editor, OptionalKey, RequiredKey
from app.db.tx import idempotent_write
from app.schemas import (
    CloseRelRequest,
    CreateRelRequest,
    SupersedeRelRequest,
    UtcDateTime,
)
from app.services import rel_service

router = APIRouter(prefix="/api/v1", tags=["rels"])


@router.post("/rels", status_code=201)
def create_rel(payload: CreateRelRequest, context: Editor, key: RequiredKey):
    return idempotent_write(
        lambda s: rel_service.create_rel(s, payload),
        context=context,
        key=key,
        endpoint="POST:/api/v1/rels",
        payload=payload.model_dump(mode="json"),
    )


@router.get("/rels")
def list_rels(db: Db, ci_id: int | None = None, rel_type_id: int | None = None, as_of: UtcDateTime | None = None):
    return rel_service.list_rels(db, ci_id=ci_id, rel_type_id=rel_type_id, as_of=as_of)


@router.post("/rels/{rel_guid}/close")
def close_rel(rel_guid: UUID, payload: CloseRelRequest, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: rel_service.close_rel(s, str(rel_guid), payload),
        context=context,
        key=key,
        endpoint=f"POST:/api/v1/rels/{rel_guid}/close",
        payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.post("/rels/{rel_guid}/supersede")
def supersede_rel(rel_guid: UUID, payload: SupersedeRelRequest, context: Editor, key: RequiredKey):
    return idempotent_write(
        lambda s: rel_service.supersede_rel(s, str(rel_guid), payload),
        context=context,
        key=key,
        endpoint=f"POST:/api/v1/rels/{rel_guid}/supersede",
        payload=payload.model_dump(mode="json"),
        status_code=200,
    )
