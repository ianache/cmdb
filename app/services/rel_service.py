"""Relations and their validity. Validity is inclusive on both ends when queried; two periods
overlap only if they share more than a boundary instant, so a successor can start where the
previous one ended."""
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    ArityViolationError,
    CiTypeMismatchError,
    NotFoundError,
    TemporalOverlapError,
)
from app.schemas import (
    CloseRelRequest,
    CreateRelRequest,
    RelRoleInput,
    SupersedeRelRequest,
    utc_now,
)
from app.services import change_service
from app.services.audit_service import record
from app.services.catalog_service import ALLOWED_TYPES
from app.services.common import insert, require_row


def _validate_roles(session: Session, rel_type_id: int, roles: list[RelRoleInput]) -> dict[int, RelRoleInput]:
    """Check arity and CI types, and lock both CIs so writes on the same pair run one at a time."""
    by_slot = {r.role_slot: r for r in roles}
    if len(roles) != 2 or set(by_slot) != {1, 2} or by_slot[1].ci_id == by_slot[2].ci_id:
        raise ArityViolationError("A rel needs exactly slots 1 and 2, held by two different CIs")
    require_row(session, "rel_type", rel_type_id)

    ci_ids = sorted(r.ci_id for r in roles)
    cis = session.execute(
        text(
            "SELECT id, ci_type_id, environment, criticality FROM ci WHERE id IN :ids ORDER BY id FOR UPDATE"
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ci_ids},
    ).mappings().all()
    ci_types = {ci["id"]: ci["ci_type_id"] for ci in cis}
    change_service.check(session, *cis)
    for role in roles:
        if role.ci_id not in ci_types:
            raise NotFoundError(f"ci id={role.ci_id} not found")
        role_type = require_row(session, "rel_role_type", role.rel_role_type_id)
        allowed = session.execute(
            text(f"SELECT 1 FROM {ALLOWED_TYPES} a WHERE rel_role_type_id = :role AND ci_type_id = :type"),
            {"role": role.rel_role_type_id, "type": ci_types[role.ci_id]},
        ).first()
        if (
            role_type["rel_type_id"] != rel_type_id
            or role_type["role_slot"] != role.role_slot
            or not allowed
        ):
            raise CiTypeMismatchError(f"ci id={role.ci_id} is not allowed in slot {role.role_slot}")
    return by_slot


def _ensure_no_overlap(
    session: Session, rel_type_id: int, roles: dict[int, RelRoleInput], start: datetime, end: datetime | None
) -> None:
    overlap = session.execute(
        text("""
            SELECT r.id
            FROM rel r
            JOIN rel_role rr1 ON rr1.rel_id = r.id AND rr1.role_slot = 1
            JOIN rel_role rr2 ON rr2.rel_id = r.id AND rr2.role_slot = 2
            WHERE r.rel_type_id = :rel_type_id AND rr1.ci_id = :ci_1 AND rr2.ci_id = :ci_2
              AND (r.thru_date IS NULL OR r.thru_date > :start)
              AND (:end IS NULL OR r.from_date < :end)
            LIMIT 1
        """),
        {"rel_type_id": rel_type_id, "ci_1": roles[1].ci_id, "ci_2": roles[2].ci_id, "start": start, "end": end},
    ).first()
    if overlap:
        raise TemporalOverlapError("The period overlaps another relation of the same type between these CIs")


def _insert_rel(
    session: Session,
    guid: str,
    rel_type_id: int,
    roles: dict[int, RelRoleInput],
    start: datetime,
    end: datetime | None,
) -> None:
    rel_id = insert(
        session,
        "INSERT INTO rel (guid, rel_type_id, from_date, thru_date) VALUES (:guid, :type, :start, :end)",
        guid=guid, type=rel_type_id, start=start, end=end,
    )
    for slot in (1, 2):
        insert(
            session,
            "INSERT INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)"
            " VALUES (:rel_id, :type, :role_type, :ci, :slot)",
            rel_id=rel_id, type=rel_type_id, role_type=roles[slot].rel_role_type_id, ci=roles[slot].ci_id, slot=slot,
        )
    created = {
        "guid": guid, "rel_type_id": rel_type_id, "from_date": start, "thru_date": end,
        "roles": [roles[slot].model_dump() for slot in (1, 2)],
    }
    record(session, "create", "rel", guid, after=created)


def _lock_open_rel(session: Session, guid: str) -> dict:
    row = session.execute(
        text("SELECT id, guid, rel_type_id, from_date, thru_date FROM rel WHERE guid = :guid FOR UPDATE"),
        {"guid": guid},
    ).mappings().first()
    if not row:
        raise NotFoundError(f"rel guid={guid} not found")
    if row["thru_date"] is not None:
        raise TemporalOverlapError(f"rel guid={guid} is already closed")
    # Locked too, so a baseline waits for the end of the relation.
    cis = session.execute(
        text(
            "SELECT id, environment, criticality FROM ci WHERE id IN"
            " (SELECT ci_id FROM rel_role WHERE rel_id = :id) ORDER BY id FOR UPDATE"
        ),
        {"id": row["id"]},
    ).mappings().all()
    change_service.check(session, *cis)
    return dict(row)


def _set_thru_date(session: Session, rel: dict, end: datetime) -> None:
    if end < rel["from_date"]:
        raise TemporalOverlapError("thru_date cannot be earlier than from_date")
    session.execute(text("UPDATE rel SET thru_date = :end WHERE id = :id"), {"end": end, "id": rel["id"]})
    record(session, "close", "rel", rel["guid"], {"thru_date": rel["thru_date"]}, {"thru_date": end})


def create_rel(session: Session, payload: CreateRelRequest) -> dict:
    if payload.thru_date is not None and payload.from_date > payload.thru_date:
        raise TemporalOverlapError("from_date must be <= thru_date")
    roles = _validate_roles(session, payload.rel_type_id, payload.roles)
    _ensure_no_overlap(session, payload.rel_type_id, roles, payload.from_date, payload.thru_date)
    _insert_rel(session, str(payload.guid), payload.rel_type_id, roles, payload.from_date, payload.thru_date)
    return {"guid": str(payload.guid), "rel_type_id": payload.rel_type_id}


def close_rel(session: Session, guid: str, payload: CloseRelRequest) -> dict:
    _set_thru_date(session, _lock_open_rel(session, guid), payload.thru_date)
    return {"guid": guid, "thru_date": payload.thru_date.isoformat()}


def supersede_rel(session: Session, old_guid: str, payload: SupersedeRelRequest) -> dict:
    old = _lock_open_rel(session, old_guid)
    roles = _validate_roles(session, old["rel_type_id"], payload.new_roles)
    _set_thru_date(session, old, payload.effective_date)
    _ensure_no_overlap(session, old["rel_type_id"], roles, payload.effective_date, None)
    _insert_rel(session, str(payload.new_guid), old["rel_type_id"], roles, payload.effective_date, None)
    return {"superseded_guid": old_guid, "new_guid": str(payload.new_guid)}


def list_rels(
    session: Session, ci_id: int | None = None, rel_type_id: int | None = None, as_of: datetime | None = None
) -> list[dict]:
    rows = session.execute(
        text("""
            SELECT r.guid, r.rel_type_id, r.from_date, r.thru_date, rr.role_slot, rr.rel_role_type_id, rr.ci_id
            FROM rel r
            JOIN rel_role rr ON rr.rel_id = r.id
            WHERE r.from_date <= :as_of AND (r.thru_date IS NULL OR r.thru_date >= :as_of)
              AND (:type IS NULL OR r.rel_type_id = :type)
              AND (:ci IS NULL OR EXISTS (SELECT 1 FROM rel_role x WHERE x.rel_id = r.id AND x.ci_id = :ci))
            ORDER BY r.id, rr.role_slot
        """),
        {"as_of": as_of or utc_now(), "type": rel_type_id, "ci": ci_id},
    ).mappings()

    result: dict[str, dict] = {}
    for row in rows:
        rel = result.setdefault(
            row["guid"],
            {
                "guid": row["guid"],
                "rel_type_id": row["rel_type_id"],
                "from_date": row["from_date"].isoformat(),
                "thru_date": row["thru_date"].isoformat() if row["thru_date"] else None,
                "roles": [],
            },
        )
        rel["roles"].append({k: row[k] for k in ("role_slot", "rel_role_type_id", "ci_id")})
    return list(result.values())
