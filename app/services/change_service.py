"""Changes are managed in another tool. Here every write can carry the key of one, and the policy
says which CIs need it, by environment and criticality."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import AlreadyResolvedError, ChangeRefRequiredError
from app.schemas import ChangePolicyInput, RegularizeRequest, utc_now
from app.services.audit_service import record
from app.services.common import insert, require_row


def _protected(session: Session) -> set[tuple[str, str]]:
    if "change_policy" not in session.info:
        rows = session.execute(text("SELECT environment, criticality FROM change_policy WHERE required = 1"))
        session.info["change_policy"] = {tuple(row) for row in rows}
    return session.info["change_policy"]


def check(session: Session, *states: dict) -> None:
    """Call it with every CI a write touches, as it was and as it ends up, before the write returns."""
    context = session.info["write_context"]
    if context.change_ref:
        return
    protected = _protected(session)
    ci_ids = {state["id"] for state in states if (state["environment"], state["criticality"]) in protected}
    if not ci_ids:
        return
    if not context.emergency:
        raise ChangeRefRequiredError(f"CIs {', '.join(map(str, sorted(ci_ids)))} only change with a change reference")
    if "emergency_change" not in session.info:
        session.info["emergency_change"] = insert(
            session,
            "INSERT INTO emergency_change (occurred_at, actor, reason, request_id)"
            " VALUES (:at, :actor, :reason, :request_id)",
            at=utc_now(), actor=context.principal.subject, reason=context.reason, request_id=context.request_id,
        )
    for ci_id in sorted(ci_ids):
        session.execute(
            text("INSERT IGNORE INTO emergency_change_ci (emergency_change_id, ci_id) VALUES (:id, :ci)"),
            {"id": session.info["emergency_change"], "ci": ci_id},
        )


def check_ids(session: Session, *ci_ids: int) -> None:
    """Locks them, so none becomes protected while the write goes on."""
    check(session, *[require_row(session, "ci", ci_id, lock=True) for ci_id in sorted(set(ci_ids))])


def policy(session: Session) -> list[dict]:
    rows = session.execute(
        text("SELECT environment, criticality, required FROM change_policy ORDER BY environment, criticality")
    )
    return [dict(row) | {"required": bool(row["required"])} for row in rows.mappings()]


def update_policy(session: Session, payload: ChangePolicyInput) -> dict:
    session.execute(text("SELECT environment FROM change_policy FOR UPDATE"))
    before = policy(session)
    for rule in payload.rules:
        session.execute(
            text(
                "UPDATE change_policy SET required = :required"
                " WHERE environment = :environment AND criticality = :criticality"
            ),
            rule.model_dump(),
        )
    after = policy(session)
    record(session, "update", "change_policy", "change_policy", {"rules": before}, {"rules": after})
    return {"rules": after}


def _view(row, ci_ids: list[int]) -> dict:
    return {
        "id": row["id"], "occurred_at": row["occurred_at"].isoformat(), "actor": row["actor"],
        "reason": row["reason"], "request_id": row["request_id"], "ci_ids": ci_ids, "change_ref": row["change_ref"],
        "regularized_at": row["regularized_at"] and row["regularized_at"].isoformat(),
        "regularized_by": row["regularized_by"],
    }


def _ci_ids(session: Session, emergency_id: int) -> list[int]:
    return list(session.execute(
        text("SELECT ci_id FROM emergency_change_ci WHERE emergency_change_id = :id ORDER BY ci_id"),
        {"id": emergency_id},
    ).scalars())


def emergencies(session: Session, pending: bool | None, cursor: int | None, limit: int) -> dict:
    """Newest first."""
    rows = session.execute(
        text(
            "SELECT * FROM emergency_change WHERE (:pending IS NULL OR (change_ref IS NULL) = :pending)"
            " AND (:cursor IS NULL OR id < :cursor) ORDER BY id DESC LIMIT :limit"
        ),
        {"pending": pending, "cursor": cursor, "limit": limit + 1},
    ).mappings().all()
    items = [_view(row, _ci_ids(session, row["id"])) for row in rows[:limit]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}


def regularize(session: Session, emergency_id: int, payload: RegularizeRequest) -> dict:
    before = require_row(session, "emergency_change", emergency_id, lock=True)
    if before["change_ref"]:
        raise AlreadyResolvedError(f"It already has the change {before['change_ref']}")
    session.execute(
        text(
            "UPDATE emergency_change SET change_ref = :ref, regularized_at = :at, regularized_by = :by WHERE id = :id"
        ),
        {
            "ref": payload.change_ref, "at": utc_now(), "id": emergency_id,
            "by": session.info["write_context"].principal.subject,
        },
    )
    after = _view(require_row(session, "emergency_change", emergency_id), _ci_ids(session, emergency_id))
    record(session, "regularize", "emergency_change", emergency_id, {"change_ref": None}, after)
    return after
