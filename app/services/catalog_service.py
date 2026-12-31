from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import ArityViolationError
from app.schemas import CiTypeInput, RelTypeInput
from app.services.audit_service import record
from app.services.common import insert, require_row


def create_ci_type(session: Session, payload: CiTypeInput) -> dict:
    new_id = insert(
        session,
        "INSERT INTO ci_type (code, name, description) VALUES (:code, :name, :description)",
        **payload.model_dump(),
    )
    created = {"id": new_id} | payload.model_dump()
    record(session, "create", "ci_type", new_id, after=created)
    return created


def list_ci_types(session: Session) -> list[dict]:
    rows = session.execute(text("SELECT id, code, name, description FROM ci_type WHERE is_active = 1 ORDER BY code"))
    return [dict(r) for r in rows.mappings()]


def create_rel_type(session: Session, payload: RelTypeInput) -> dict:
    if sorted(role.role_slot for role in payload.roles) != [1, 2]:
        raise ArityViolationError("A rel_type needs exactly the role slots 1 and 2")
    for role in payload.roles:
        require_row(session, "ci_type", role.allowed_ci_type_id)

    fields = payload.model_dump(exclude={"roles"})
    rel_type_id = insert(
        session, "INSERT INTO rel_type (code, name, description) VALUES (:code, :name, :description)", **fields
    )
    roles = []
    for role in payload.roles:
        role_id = insert(
            session,
            "INSERT INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)"
            " VALUES (:rel_type_id, :allowed_ci_type_id, :role_slot, :name, :description)",
            rel_type_id=rel_type_id,
            **role.model_dump(),
        )
        roles.append({"id": role_id} | role.model_dump())
    created = {"id": rel_type_id} | fields | {"roles": roles}
    record(session, "create", "rel_type", rel_type_id, after=created)
    return created


def list_rel_types(session: Session) -> list[dict]:
    types = [
        dict(r) | {"roles": []}
        for r in session.execute(
            text("SELECT id, code, name, description FROM rel_type WHERE is_active = 1 ORDER BY code")
        ).mappings()
    ]
    by_id = {t["id"]: t for t in types}
    roles = session.execute(
        text(
            "SELECT id, rel_type_id, allowed_ci_type_id, role_slot, name, description"
            " FROM rel_role_type ORDER BY role_slot"
        )
    ).mappings()
    for role in roles:
        if role["rel_type_id"] in by_id:
            by_id[role["rel_type_id"]]["roles"].append({k: v for k, v in role.items() if k != "rel_type_id"})
    return types
