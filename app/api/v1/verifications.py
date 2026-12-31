from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CatalogAdmin, Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import DiscrepancyFilters, ResolveRequest, VerificationInput, VerificationPolicyInput
from app.services import verification_service

router = APIRouter(prefix="/api/v1", tags=["verification"])


@router.get("/verification-policy")
def get_verification_policy(db: Db):
    """How many days a verification lasts, by criticality."""
    return {"days": verification_service.policy(db)}


@router.patch("/verification-policy")
def update_verification_policy(payload: VerificationPolicyInput, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: verification_service.update_policy(s, payload),
        context=context, key=key, endpoint="PATCH:/api/v1/verification-policy", payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.get("/cis/{ci_id}/verifications")
def list_verifications(ci_id: int, db: Db):
    return verification_service.verifications(db, ci_id)


@router.post("/cis/{ci_id}/verifications", status_code=201)
def verify(ci_id: int, payload: VerificationInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: verification_service.verify(s, ci_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/cis/{ci_id}/verifications",
        payload=payload.model_dump(mode="json"),
    )


@router.get("/discrepancies")
def list_discrepancies(filters: Annotated[DiscrepancyFilters, Query()], db: Db):
    return verification_service.discrepancies(db, filters)


@router.post("/discrepancies/{discrepancy_id}/resolve")
def resolve(discrepancy_id: int, payload: ResolveRequest, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: verification_service.resolve(s, discrepancy_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/discrepancies/{discrepancy_id}/resolve",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
