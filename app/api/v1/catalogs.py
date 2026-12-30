from fastapi import APIRouter

from app.api.deps import CatalogAdmin, Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import CiInput, CiPatch, CiTypeInput, RelTypeInput
from app.services import catalog_service

router = APIRouter(prefix="/api/v1", tags=["catalogs"])


def _write(service, payload, context, key, endpoint):
    return idempotent_write(
        lambda s: service(s, payload),
        context=context,
        key=key,
        endpoint=endpoint,
        payload=payload.model_dump(mode="json"),
    )


@router.post("/ci-types", status_code=201)
def create_ci_type(payload: CiTypeInput, context: CatalogAdmin, key: OptionalKey = None):
    return _write(catalog_service.create_ci_type, payload, context, key, "POST:/api/v1/ci-types")


@router.get("/ci-types")
def list_ci_types(db: Db):
    return catalog_service.list_ci_types(db)


@router.post("/cis", status_code=201)
def create_ci(payload: CiInput, context: Editor, key: OptionalKey = None):
    return _write(catalog_service.create_ci, payload, context, key, "POST:/api/v1/cis")


@router.get("/cis/{ci_id}")
def get_ci(ci_id: int, db: Db):
    return catalog_service.get_ci(db, ci_id)


@router.patch("/cis/{ci_id}")
def update_ci(ci_id: int, payload: CiPatch, context: Editor, key: OptionalKey = None):
    return idempotent_write(
        lambda s: catalog_service.update_ci(s, ci_id, payload),
        context=context,
        key=key,
        endpoint=f"PATCH:/api/v1/cis/{ci_id}",
        payload=payload.model_dump(mode="json"),
        status_code=200,
    )


@router.post("/rel-types", status_code=201)
def create_rel_type(payload: RelTypeInput, context: CatalogAdmin, key: OptionalKey = None):
    return _write(catalog_service.create_rel_type, payload, context, key, "POST:/api/v1/rel-types")


@router.get("/rel-types")
def list_rel_types(db: Db):
    return catalog_service.list_rel_types(db)
