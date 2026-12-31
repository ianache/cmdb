"""Checks of CIs against reality, and what is decided about each difference."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import AlreadyResolvedError, NotAnAttributeError, NothingDiffersError, TemporalOverlapError
from app.schemas import (
    DiscrepancyFilters,
    ResolveRequest,
    VerificationInput,
    VerificationPolicyInput,
    utc_now,
)
from app.services import ci_service, provenance_service
from app.services.audit_service import record
from app.services.common import insert, require_row


def policy(session: Session) -> dict[str, int]:
    return dict(session.execute(text("SELECT criticality, days FROM verification_policy ORDER BY days")).all())


def update_policy(session: Session, payload: VerificationPolicyInput) -> dict:
    session.execute(text("SELECT criticality FROM verification_policy FOR UPDATE"))
    before = policy(session)
    for criticality, days in payload.days.items():
        session.execute(
            text("UPDATE verification_policy SET days = :days WHERE criticality = :criticality"),
            {"days": days, "criticality": criticality},
        )
    after = policy(session)
    record(session, "update", "verification_policy", "verification_policy", before, after)
    return {"days": after}


def verify(session: Session, ci_id: int, payload: VerificationInput) -> dict:
    ci = require_row(session, "ci", ci_id, lock=True)
    now = utc_now()
    at = payload.verified_at or now
    if at > now:
        raise TemporalOverlapError("The date cannot be in the future")
    principal = session.info["write_context"].principal
    fields = {
        "ci_id": ci_id, "verified_at": at, "actor": principal.subject, "actor_name": principal.name,
        "result": payload.result, "note": payload.note,
    }
    new_id = insert(
        session,
        f"INSERT INTO ci_verification ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})",
        **fields,
    )
    record(session, "verify", "ci_verification", new_id, after={"id": new_id} | fields)
    found = []
    for difference in payload.differences:
        recorded = None if difference.attribute == "other" else ci[difference.attribute]
        if recorded == difference.found:
            raise NothingDiffersError(f"{difference.attribute} is already recorded as {recorded}")
        found.append(
            provenance_service.differ(session, ci_id, difference.attribute, recorded, difference.found, None, at)
        )
    return {"id": new_id} | fields | {"verified_at": at.isoformat(), "discrepancy_ids": found}


def verifications(session: Session, ci_id: int) -> list[dict]:
    """Newest first."""
    require_row(session, "ci", ci_id)
    rows = session.execute(
        text(
            "SELECT id, verified_at, actor_name, result, note FROM ci_verification WHERE ci_id = :ci"
            " ORDER BY verified_at DESC, id DESC"
        ),
        {"ci": ci_id},
    ).mappings()
    return [dict(row) | {"verified_at": row["verified_at"].isoformat()} for row in rows]


def _view(row: dict, source: str | None) -> dict:
    names = ("id", "ci_id", "attribute", "recorded_value", "found_value", "resolution", "note", "resolved_by")
    return {name: row[name] for name in names} | {
        "source": source, "opened_at": row["opened_at"].isoformat(),
        "resolved_at": row["resolved_at"] and row["resolved_at"].isoformat(),
    }


def discrepancies(session: Session, filters: DiscrepancyFilters) -> dict:
    """By ascending id, so the oldest come first. `source` is null if a person found it."""
    rows = session.execute(
        text(
            "SELECT d.*, s.code AS source FROM discrepancy d LEFT JOIN data_source s ON s.id = d.source_id"
            " WHERE (:open IS NULL OR (d.resolved_at IS NULL) = :open) AND (:ci_id IS NULL OR d.ci_id = :ci_id)"
            " AND (:source IS NULL OR s.code = :source) AND (:cursor IS NULL OR d.id > :cursor)"
            " ORDER BY d.id LIMIT :limit"
        ),
        filters.model_dump() | {"limit": filters.limit + 1},
    ).mappings().all()
    items = [_view(row, row["source"]) for row in rows[:filters.limit]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > filters.limit else None}


def resolve(session: Session, discrepancy_id: int, payload: ResolveRequest) -> dict:
    """ACCEPT writes the value that was found; KEEP and FIXED only close it."""
    row = require_row(session, "discrepancy", discrepancy_id)
    # The source, the CI and the discrepancy, in the order in which a load locks them.
    if row["source_id"]:
        require_row(session, "data_source", row["source_id"], lock=True)
    ci = ci_service.stored(session, row["ci_id"], lock=True)
    row = require_row(session, "discrepancy", discrepancy_id, lock=True)
    if row["resolved_at"]:
        raise AlreadyResolvedError(f"It was already closed as {row['resolution']}")
    source = require_row(session, "data_source", row["source_id"])["code"] if row["source_id"] else None
    if payload.resolution == "ACCEPT" and row["attribute"] == "other":
        raise NotAnAttributeError("There is no attribute to write: correct it and close this as FIXED")
    after = provenance_service.close(session, row, payload.resolution, payload.note)
    if payload.resolution == "ACCEPT" and ci[row["attribute"]] != row["found_value"]:
        writer = provenance_service.source(session, source or provenance_service.MANUAL)
        ci_service.write_ci(session, ci, {row["attribute"]: row["found_value"]}, writer)
    return _view(after, source)
