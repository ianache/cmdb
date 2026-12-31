from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import ArityViolationError
from app.schemas import CiTypeInput, RelTypeInput, RelTypePatch
from app.services.audit_service import record
from app.services.common import insert, require_row

# With the types that the version before 0009 writes while it still runs. Goes away with that column, once copied.
ALLOWED_TYPES = """(
    SELECT rel_role_type_id, ci_type_id FROM rel_role_allowed_type
    UNION SELECT id, allowed_ci_type_id FROM rel_role_type WHERE allowed_ci_type_id IS NOT NULL
)"""


def create_ci_type(session: Session, payload: CiTypeInput) -> dict:
    new_id = insert(
        session,
        "INSERT INTO ci_type (code, name, description, is_service) VALUES (:code, :name, :description, :is_service)",
        **payload.model_dump(),
    )
    created = {"id": new_id} | payload.model_dump()
    record(session, "create", "ci_type", new_id, after=created)
    return created


def list_ci_types(session: Session) -> list[dict]:
    rows = session.execute(
        text("SELECT id, code, name, description, is_service FROM ci_type WHERE is_active = 1 ORDER BY code")
    )
    return [dict(r) | {"is_service": bool(r["is_service"])} for r in rows.mappings()]


def _allow(session: Session, rel_role_type_id: int, ci_type_ids: list[int]) -> None:
    for ci_type_id in sorted(set(ci_type_ids)):
        require_row(session, "ci_type", ci_type_id)
        session.execute(
            text("INSERT IGNORE INTO rel_role_allowed_type (rel_role_type_id, ci_type_id) VALUES (:role, :type)"),
            {"role": rel_role_type_id, "type": ci_type_id},
        )


def create_rel_type(session: Session, payload: RelTypeInput) -> dict:
    if sorted(role.role_slot for role in payload.roles) != [1, 2]:
        raise ArityViolationError("A rel_type needs exactly the role slots 1 and 2")
    rel_type_id = insert(
        session,
        "INSERT INTO rel_type (code, name, description, impact_direction, handles_data)"
        " VALUES (:code, :name, :description, :impact_direction, :handles_data)",
        **payload.model_dump(exclude={"roles"}),
    )
    for role in payload.roles:
        role_id = insert(
            session,
            "INSERT INTO rel_role_type (rel_type_id, role_slot, name, description)"
            " VALUES (:rel_type_id, :role_slot, :name, :description)",
            rel_type_id=rel_type_id,
            **role.model_dump(exclude={"allowed_ci_type_ids"}),
        )
        _allow(session, role_id, role.allowed_ci_type_ids)
    [created] = _rel_types(session, rel_type_id)
    record(session, "create", "rel_type", rel_type_id, after=created)
    return created


def update_rel_type(session: Session, rel_type_id: int, payload: RelTypePatch) -> dict:
    """Adds CI types to its roles, never removes them, so the relations it has stay valid."""
    require_row(session, "rel_type", rel_type_id, lock=True)
    [before] = _rel_types(session, rel_type_id)
    if payload.impact_direction:
        session.execute(
            text("UPDATE rel_type SET impact_direction = :direction WHERE id = :id"),
            {"direction": payload.impact_direction, "id": rel_type_id},
        )
    role_ids = {role["role_slot"]: role["id"] for role in before["roles"]}
    for role in payload.roles:
        _allow(session, role_ids[role.role_slot], role.add_ci_type_ids)
    [after] = _rel_types(session, rel_type_id)
    record(session, "update", "rel_type", rel_type_id, before, after)
    return after


def list_rel_types(session: Session) -> list[dict]:
    return _rel_types(session)


def _rel_types(session: Session, rel_type_id: int | None = None) -> list[dict]:
    """The active ones, or the one asked for."""
    rows = session.execute(
        text(
            "SELECT id, code, name, description, impact_direction, handles_data FROM rel_type"
            " WHERE IF(:id IS NULL, is_active = 1, id = :id) ORDER BY code"
        ),
        {"id": rel_type_id},
    ).mappings()
    by_id = {row["id"]: dict(row) | {"handles_data": bool(row["handles_data"]), "roles": []} for row in rows}
    roles = session.execute(
        text(
            "SELECT r.id, r.rel_type_id, r.role_slot, r.name, r.description, a.ci_type_id"
            f" FROM rel_role_type r JOIN {ALLOWED_TYPES} a ON a.rel_role_type_id = r.id"
            " WHERE :id IS NULL OR r.rel_type_id = :id ORDER BY r.rel_type_id, r.role_slot, a.ci_type_id"
        ),
        {"id": rel_type_id},
    ).mappings()
    for row in roles:
        if not (rel_type := by_id.get(row["rel_type_id"])):
            continue
        if not rel_type["roles"] or rel_type["roles"][-1]["id"] != row["id"]:
            fields = {name: row[name] for name in ("id", "role_slot", "name", "description")}
            rel_type["roles"].append(fields | {"allowed_ci_type_ids": []})
        rel_type["roles"][-1]["allowed_ci_type_ids"].append(row["ci_type_id"])
    return list(by_id.values())
