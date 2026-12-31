from fastapi import APIRouter

from app.api.deps import CatalogAdmin, Db, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import PartyInput, PartyKind, PartyPatch
from app.services import party_service

router = APIRouter(prefix="/api/v1", tags=["parties"])


@router.get("/parties")
def list_parties(db: Db, kind: PartyKind | None = None, include_inactive: bool = False):
    return party_service.list_parties(db, kind, include_inactive)


@router.post("/parties", status_code=201)
def create_party(payload: PartyInput, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: party_service.create_party(s, payload),
        context=context, key=key, endpoint="POST:/api/v1/parties", payload=payload.model_dump(mode="json"),
    )


@router.patch("/parties/{party_id}")
def update_party(party_id: int, payload: PartyPatch, context: CatalogAdmin, key: OptionalKey = None):
    return idempotent_write(
        lambda s: party_service.update_party(s, party_id, payload),
        context=context, key=key, endpoint=f"PATCH:/api/v1/parties/{party_id}",
        payload=payload.model_dump(mode="json"), status_code=200,
    )
