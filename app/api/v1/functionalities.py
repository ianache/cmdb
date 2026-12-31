from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import (
    CloseEdgeRequest,
    EdgeChildInput,
    FunctionalityInput,
    FunctionalityPatch,
    UtcDateTime,
)
from app.services import functionality_service, trace_service

router = APIRouter(prefix="/api/v1", tags=["functionalities"])

AsOf = Annotated[UtcDateTime | None, Query(description="How it was at this time; now if missing")]


def _request(payload: FunctionalityInput | EdgeChildInput) -> dict:
    """Without a date it is the request of the version before 0014, so its idempotency keys still count."""
    return payload.model_dump(mode="json", exclude=set() if payload.from_date else {"from_date"})


@router.post("/functionalities", status_code=201)
def create_functionality(payload: FunctionalityInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: functionality_service.create_functionality(s, payload),
        context=context,
        key=key,
        endpoint="POST:/api/v1/functionalities",
        payload=_request(payload),
    )


@router.post("/functionalities/{functionality_id}/edges", status_code=201)
def link_edge(functionality_id: int, payload: EdgeChildInput, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: functionality_service.link_edge(
            s, functionality_id, payload.child_functionality_id, payload.from_date
        ),
        context=context,
        key=key,
        endpoint=f"POST:/api/v1/functionalities/{functionality_id}/edges",
        payload=_request(payload),
    )


@router.patch("/functionalities/{functionality_id}")
def reanchor(functionality_id: int, payload: FunctionalityPatch, context: Editor, key: OptionalKey = None):
    """Anchor it to another CI from a date on."""
    return idempotent_write(
        lambda s: functionality_service.reanchor(s, functionality_id, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/functionalities/{functionality_id}",
        payload=payload.model_dump(mode="json"), status_code=200,
    )


@router.post("/functionalities/{functionality_id}/edges/{child_id}/close")
def close_edge(
    functionality_id: int, child_id: int, payload: CloseEdgeRequest, context: Editor, key: OptionalKey = None
):
    return idempotent_write(
        lambda s: functionality_service.close_edge(s, functionality_id, child_id, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/functionalities/{functionality_id}/edges/{child_id}/close",
        payload=payload.model_dump(mode="json"), status_code=200,
    )


@router.get("/functionalities/{functionality_id}/ancestors")
def ancestors(functionality_id: int, db: Db, as_of: AsOf = None):
    return functionality_service.ancestors(db, functionality_id, as_of)


@router.get("/functionalities/{functionality_id}/descendants")
def descendants(functionality_id: int, db: Db, as_of: AsOf = None):
    return functionality_service.descendants(db, functionality_id, as_of)


@router.get("/functionalities/{functionality_id}/test-cases")
def test_cases(functionality_id: int, db: Db):
    return trace_service.list_test_cases(db, functionality_id)
