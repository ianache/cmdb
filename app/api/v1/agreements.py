from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import AgreementFilters, AgreementInput, AgreementPatch, CoverInput
from app.services import agreement_service

router = APIRouter(prefix="/api/v1", tags=["agreements"])


@router.get("/agreements")
def search_agreements(filters: Annotated[AgreementFilters, Query()], db: Db):
    return agreement_service.search(db, filters)


@router.post("/agreements", status_code=201)
def create_agreement(payload: AgreementInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: agreement_service.create(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/agreements", payload=payload.model_dump(mode="json"),
    )


@router.get("/agreements/{agreement_id}")
def get_agreement(agreement_id: int, db: Db):
    """Its CIs are in `GET /cis?agreement_id=`."""
    return agreement_service.get(db, agreement_id)


@router.patch("/agreements/{agreement_id}")
def update_agreement(agreement_id: int, payload: AgreementPatch, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: agreement_service.update(s, agreement_id, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/agreements/{agreement_id}",
        payload=payload.model_dump(mode="json"), status_code=200,
    )


@router.post("/agreements/{agreement_id}/cis", status_code=201)
def cover_cis(agreement_id: int, payload: CoverInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: agreement_service.cover(s, agreement_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/agreements/{agreement_id}/cis",
        payload=payload.model_dump(mode="json"),
    )


@router.post("/agreements/{agreement_id}/cis/{ci_id}/close")
def uncover_ci(agreement_id: int, ci_id: int, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: agreement_service.uncover(s, agreement_id, ci_id),
        context=context, key=key, endpoint=f"POST:/api/v1/agreements/{agreement_id}/cis/{ci_id}/close", payload={},
        status_code=200,
    )
