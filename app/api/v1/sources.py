from fastapi import APIRouter

from app.api.deps import CatalogAdmin, Db, Editor, OptionalKey
from app.db.tx import idempotent_write, rehearse
from app.schemas import LoadInput, SourceInput, SourcePatch
from app.services import load_service, provenance_service

router = APIRouter(prefix="/api/v1", tags=["sources"])


@router.get("/sources")
def list_sources(db: Db):
    return provenance_service.list_sources(db)


@router.post("/sources", status_code=201)
def create_source(payload: SourceInput, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: provenance_service.create_source(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/sources", payload=payload.model_dump(mode="json"),
    )


@router.patch("/sources/{code}")
def update_source(code: str, payload: SourcePatch, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: provenance_service.update_source(s, code, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/sources/{code}", payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.post("/sources/{code}/loads")
def load(code: str, payload: LoadInput, context: Editor, key: OptionalKey = None):
    """All the items or none. With `dry_run` it only tells what it would do."""
    if payload.dry_run:
        return rehearse(lambda s: load_service.load(s, code, payload), context=context)
    return idempotent_write(
        lambda s: load_service.load(s, code, payload),
        context=context, key=key, endpoint=f"POST:/api/v1/sources/{code}/loads",
        payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.get("/cis/{ci_id}/sources")
def get_ci_sources(ci_id: int, db: Db):
    return provenance_service.of_ci(db, ci_id)
