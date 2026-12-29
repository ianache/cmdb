import time
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    CiTypeMismatchError,
    ConcurrencyDeadlockError,
    RelNotFoundError,
    TemporalOverlapError,
)
from app.schemas import CreateRelRequest, SupersedeRelRequest

DEADLOCK_ERRNOS = {1205, 1213}


def _extract_mysql_errno(exc: OperationalError) -> int | None:
    orig = getattr(exc, "orig", None)
    if orig and getattr(orig, "args", None):
        return orig.args[0]
    return None


def create_rel_atomic(session: Session, payload: CreateRelRequest) -> dict:
    for role in payload.roles:
        row = session.execute(
            text("""
                SELECT c.ci_type_id AS ci_type, rrt.allowed_ci_type_id AS allowed_type
                FROM ci c
                JOIN rel_role_type rrt ON rrt.id = :rrt_id
                WHERE c.id = :ci_id AND rrt.rel_type_id = :rel_type_id
            """),
            {
                "ci_id": role.ci_id,
                "rrt_id": role.rel_role_type_id,
                "rel_type_id": payload.rel_type_id,
            },
        ).mappings().first()
        if not row or row["ci_type"] != row["allowed_type"]:
            raise CiTypeMismatchError("CI type does not match allowed role type")

    session.execute(
        text("""
            INSERT INTO rel (guid, rel_type_id, from_date, thru_date)
            VALUES (:guid, :rel_type_id, :from_date, :thru_date)
        """),
        {
            "guid": str(payload.guid),
            "rel_type_id": payload.rel_type_id,
            "from_date": payload.from_date.replace(tzinfo=None),
            "thru_date": payload.thru_date.replace(tzinfo=None) if payload.thru_date else None,
        },
    )
    rel_id = session.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

    for role in payload.roles:
        session.execute(
            text("""
                INSERT INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)
                VALUES (:rel_id, :rel_type_id, :rrt_id, :ci_id, :slot)
            """),
            {
                "rel_id": rel_id,
                "rel_type_id": payload.rel_type_id,
                "rrt_id": role.rel_role_type_id,
                "ci_id": role.ci_id,
                "slot": role.role_slot,
            },
        )
    return {"guid": str(payload.guid), "rel_type_id": payload.rel_type_id}


def supersede_rel_with_retry(
    session_factory,
    old_guid: str,
    payload: SupersedeRelRequest,
    max_attempts: int = 3,
) -> dict:
    for attempt in range(1, max_attempts + 1):
        try:
            with session_factory() as session:
                with session.begin():
                    return _supersede_rel_tx(session, old_guid, payload)
        except OperationalError as exc:
            errno = _extract_mysql_errno(exc)
            if errno in DEADLOCK_ERRNOS and attempt < max_attempts:
                time.sleep(0.05 * (2 ** (attempt - 1)))
                continue
            if errno in DEADLOCK_ERRNOS:
                raise ConcurrencyDeadlockError("Deadlock retrying supersede_rel") from exc
            raise


def _supersede_rel_tx(session: Session, old_guid: str, payload: SupersedeRelRequest) -> dict:
    old_rel = session.execute(
        text("""
            SELECT id, rel_type_id, from_date, thru_date
            FROM rel
            WHERE guid = :old_guid
            FOR UPDATE
        """),
        {"old_guid": old_guid},
    ).mappings().first()

    if not old_rel:
        raise RelNotFoundError(f"rel guid={old_guid} not found")

    for role in payload.new_roles:
        row = session.execute(
            text("""
                SELECT c.ci_type_id AS ci_type, rrt.allowed_ci_type_id AS allowed_type
                FROM ci c
                JOIN rel_role_type rrt ON rrt.id = :rrt_id
                WHERE c.id = :ci_id AND rrt.rel_type_id = :rel_type_id
            """),
            {
                "ci_id": role.ci_id,
                "rrt_id": role.rel_role_type_id,
                "rel_type_id": old_rel["rel_type_id"],
            },
        ).mappings().first()
        if not row or row["ci_type"] != row["allowed_type"]:
            raise CiTypeMismatchError("CI type does not match allowed role type")

    effective_dt = payload.effective_date.replace(tzinfo=None)
    session.execute(
        text("""
            UPDATE rel
            SET thru_date = :effective_date
            WHERE id = :old_id
              AND (thru_date IS NULL OR thru_date > :effective_date)
        """),
        {"effective_date": effective_dt, "old_id": old_rel["id"]},
    )

    roles_by_slot = {r.role_slot: r for r in payload.new_roles}
    overlap = session.execute(
        text("""
            SELECT r.id
            FROM rel r
            JOIN rel_role rr1 ON rr1.rel_id = r.id AND rr1.role_slot = 1
            JOIN rel_role rr2 ON rr2.rel_id = r.id AND rr2.role_slot = 2
            WHERE r.rel_type_id = :rel_type_id
              AND rr1.ci_id = :ci_1
              AND rr2.ci_id = :ci_2
              AND r.id <> :old_id
              AND r.from_date < '9999-12-31 23:59:59'
              AND COALESCE(r.thru_date, '9999-12-31 23:59:59') > :effective_date
            FOR UPDATE
        """),
        {
            "rel_type_id": old_rel["rel_type_id"],
            "ci_1": roles_by_slot[1].ci_id,
            "ci_2": roles_by_slot[2].ci_id,
            "old_id": old_rel["id"],
            "effective_date": effective_dt,
        },
    ).first()

    if overlap:
        raise TemporalOverlapError("Overlapping active relation already exists")

    session.execute(
        text("""
            INSERT INTO rel (guid, rel_type_id, from_date, thru_date)
            VALUES (:guid, :rel_type_id, :from_date, NULL)
        """),
        {
            "guid": str(payload.new_guid),
            "rel_type_id": old_rel["rel_type_id"],
            "from_date": effective_dt,
        },
    )
    new_rel_id = session.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

    for slot in (1, 2):
        role = roles_by_slot[slot]
        session.execute(
            text("""
                INSERT INTO rel_role (rel_id, rel_type_id, rel_role_type_id, ci_id, role_slot)
                VALUES (:rel_id, :rel_type_id, :rrt_id, :ci_id, :slot)
            """),
            {
                "rel_id": new_rel_id,
                "rel_type_id": old_rel["rel_type_id"],
                "rrt_id": role.rel_role_type_id,
                "ci_id": role.ci_id,
                "slot": slot,
            },
        )

    return {"superseded_guid": old_guid, "new_guid": str(payload.new_guid)}
