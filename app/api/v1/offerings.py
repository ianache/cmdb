from fastapi import APIRouter

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import Id, OfferingInput, OfferingPatch, OfferingStatus
from app.services import offering_service

router = APIRouter(prefix="/api/v1", tags=["services"])


@router.get("/service-catalog")
def get_service_catalog(db: Db):
    """Published offerings of active services."""
    return offering_service.service_catalog(db)


@router.get("/offerings")
def list_offerings(db: Db, service_ci_id: Id | None = None, status: OfferingStatus | None = None):
    return offering_service.list_offerings(db, service_ci_id, status)


@router.post("/offerings", status_code=201)
def create_offering(payload: OfferingInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: offering_service.create_offering(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/offerings", payload=payload.model_dump(mode="json"),
    )


@router.patch("/offerings/{offering_id}")
def update_offering(offering_id: int, payload: OfferingPatch, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: offering_service.update_offering(s, offering_id, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/offerings/{offering_id}",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
