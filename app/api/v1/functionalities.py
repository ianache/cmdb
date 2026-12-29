from fastapi import APIRouter

from app.api.deps import OptionalKey
from app.db.tx import idempotent_write
from app.schemas import FunctionalityInput
from app.services import functionality_service

router = APIRouter(prefix="/api/v1", tags=["functionalities"])


@router.post("/functionalities", status_code=201)
def create_functionality(payload: FunctionalityInput, key: OptionalKey = None):
    return idempotent_write(
        lambda s: functionality_service.create_functionality(s, payload),
        key=key,
        endpoint="POST:/api/v1/functionalities",
        payload=payload.model_dump(mode="json"),
    )
