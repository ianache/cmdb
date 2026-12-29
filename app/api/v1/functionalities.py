from fastapi import APIRouter

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import EdgeChildInput, FunctionalityInput
from app.services import functionality_service, trace_service

router = APIRouter(prefix="/api/v1", tags=["functionalities"])


@router.post("/functionalities", status_code=201)
def create_functionality(payload: FunctionalityInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: functionality_service.create_functionality(s, payload),
        context=context,
        key=key,
        endpoint="POST:/api/v1/functionalities",
        payload=payload.model_dump(mode="json"),
    )


@router.post("/functionalities/{functionality_id}/edges", status_code=201)
def link_edge(functionality_id: int, payload: EdgeChildInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: functionality_service.link_edge(s, functionality_id, payload.child_functionality_id),
        context=context,
        key=key,
        endpoint=f"POST:/api/v1/functionalities/{functionality_id}/edges",
        payload=payload.model_dump(mode="json"),
    )


@router.get("/functionalities/{functionality_id}/ancestors")
def ancestors(functionality_id: int, db: Db):
    return functionality_service.ancestors(db, functionality_id)


@router.get("/functionalities/{functionality_id}/descendants")
def descendants(functionality_id: int, db: Db):
    return functionality_service.descendants(db, functionality_id)


@router.get("/functionalities/{functionality_id}/test-cases")
def test_cases(functionality_id: int, db: Db):
    return trace_service.list_test_cases(db, functionality_id)
