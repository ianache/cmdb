"""Data sources, which one each value of a CI comes from, and the values that do not match."""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import NotFoundError
from app.schemas import SourceInput, SourcePatch, utc_now
from app.services.audit_service import record
from app.services.common import insert, require_row

MANUAL = "MANUAL"
_OPEN = "resolved_at IS NULL"


def source(session: Session, code: str) -> dict:
    row = session.execute(
        text("SELECT id, code, name, priority FROM data_source WHERE code = :code"), {"code": code}
    ).mappings().first()
    if not row:
        raise NotFoundError(f"There is no source {code}")
    rows = session.execute(
        text("SELECT attribute, priority FROM source_priority WHERE source_id = :id ORDER BY attribute"),
        {"id": row["id"]},
    )
    return dict(row) | {"attribute_priorities": dict(rows.all())}


def manual_id(session: Session) -> int:
    if "manual_source" not in session.info:
        session.info["manual_source"] = source(session, MANUAL)["id"]
    return session.info["manual_source"]


def list_sources(session: Session) -> list[dict]:
    codes = session.execute(text("SELECT code FROM data_source ORDER BY code")).scalars().all()
    return [source(session, code) for code in codes]


def _set_priorities(session: Session, source_id: int, priorities: dict[str, int]) -> None:
    for attribute, priority in priorities.items():
        session.execute(
            text(
                "INSERT INTO source_priority (source_id, attribute, priority) VALUES (:id, :attribute, :priority)"
                " ON DUPLICATE KEY UPDATE priority = :priority"
            ),
            {"id": source_id, "attribute": attribute, "priority": priority},
        )


def create_source(session: Session, payload: SourceInput) -> dict:
    new_id = insert(
        session, "INSERT INTO data_source (code, name, priority) VALUES (:code, :name, :priority)",
        **payload.model_dump(exclude={"attribute_priorities"}),
    )
    _set_priorities(session, new_id, payload.attribute_priorities)
    created = source(session, payload.code)
    record(session, "create", "data_source", new_id, after=created)
    return created


def update_source(session: Session, code: str, payload: SourcePatch) -> dict:
    require_row(session, "data_source", source(session, code)["id"], lock=True)
    before = source(session, code)
    fields = {name: before[name] for name in ("name", "priority")}
    fields |= payload.model_dump(exclude_none=True, exclude={"attribute_priorities"})
    session.execute(
        text("UPDATE data_source SET name = :name, priority = :priority WHERE id = :id"), fields | {"id": before["id"]}
    )
    _set_priorities(session, before["id"], payload.attribute_priorities)
    after = source(session, code)
    record(session, "update", "data_source", before["id"], before, after)
    return after


def of_ci(session: Session, ci_id: int) -> dict:
    """The sources that know a CI, and the ones its values come from. A value not listed was written by hand."""
    require_row(session, "ci", ci_id)
    links = session.execute(
        text(
            "SELECT s.code AS source, l.source_key, l.first_seen_at, l.last_seen_at FROM ci_source l"
            " JOIN data_source s ON s.id = l.source_id WHERE l.ci_id = :ci ORDER BY s.code"
        ),
        {"ci": ci_id},
    ).mappings()
    values = session.execute(
        text(
            "SELECT a.attribute, s.code FROM ci_attribute_source a JOIN data_source s ON s.id = a.source_id"
            " WHERE a.ci_id = :ci ORDER BY a.attribute"
        ),
        {"ci": ci_id},
    )
    return {
        "known_by": [
            dict(link) | {name: link[name].isoformat() for name in ("first_seen_at", "last_seen_at")} for link in links
        ],
        "values_from": dict(values.all()),
    }


def written(session: Session, ci_id: int, changes: dict, source_id: int) -> None:
    """Call it when a CI, already locked, gets new values. Closes the differences they settle and those
    of the source that writes them, and brings the rest up to date."""
    for attribute, value in changes.items():
        session.execute(
            text(
                "INSERT INTO ci_attribute_source (ci_id, attribute, source_id) VALUES (:ci, :attribute, :source)"
                " ON DUPLICATE KEY UPDATE source_id = :source"
            ),
            {"ci": ci_id, "attribute": attribute, "source": source_id},
        )
        for row in _open(session, ci_id, attribute):
            if row["found_value"] == value or row["source_id"] == source_id:
                close(session, row, "MATCHED", None)
            else:
                _update(session, row, value, row["found_value"])


def _update(session: Session, row: dict, recorded: str | None, found: str) -> None:
    if (row["recorded_value"], row["found_value"]) == (recorded, found):
        return
    changes = {"recorded_value": recorded, "found_value": found}
    session.execute(
        text("UPDATE discrepancy SET recorded_value = :recorded_value, found_value = :found_value WHERE id = :id"),
        changes | {"id": row["id"]},
    )
    record(session, "update", "discrepancy", row["id"], row, row | changes)


def _open(session: Session, ci_id: int, attribute: str) -> list[dict]:
    rows = session.execute(
        text(f"SELECT * FROM discrepancy WHERE ci_id = :ci AND attribute = :attribute AND {_OPEN} FOR UPDATE"),
        {"ci": ci_id, "attribute": attribute},
    ).mappings()
    return [dict(row) for row in rows]


def close(session: Session, discrepancy: dict, resolution: str, note: str | None) -> dict:
    after = discrepancy | {
        "resolution": resolution, "note": note, "resolved_at": utc_now(),
        "resolved_by": session.info["write_context"].principal.subject,
    }
    session.execute(
        text(
            "UPDATE discrepancy SET resolution = :resolution, note = :note, resolved_at = :resolved_at,"
            " resolved_by = :resolved_by WHERE id = :id"
        ),
        after,
    )
    record(session, "resolve", "discrepancy", discrepancy["id"], discrepancy, after)
    return after


def agree(session: Session, ci_id: int, attribute: str, source_id: int) -> None:
    """The source now says what is recorded."""
    for row in _open(session, ci_id, attribute):
        if row["source_id"] == source_id:
            close(session, row, "MATCHED", None)


def differ(
    session: Session, ci_id: int, attribute: str, recorded: str | None, found: str, source_id: int | None,
    at: datetime | None = None,
) -> int | None:
    """Leaves one open discrepancy per attribute and source. None if somebody already decided to keep the
    recorded value over this very one."""
    if attribute != "other":
        for row in _open(session, ci_id, attribute):
            if row["source_id"] == source_id:
                _update(session, row, recorded, found)
                return row["id"]
    if source_id is not None:
        last = session.execute(
            text(
                "SELECT resolution, recorded_value, found_value FROM discrepancy WHERE ci_id = :ci"
                " AND attribute = :attribute AND source_id = :source ORDER BY id DESC LIMIT 1"
            ),
            {"ci": ci_id, "attribute": attribute, "source": source_id},
        ).first()
        if last and tuple(last) == ("KEEP", recorded, found):
            return None
    fields = {
        "ci_id": ci_id, "attribute": attribute, "source_id": source_id, "recorded_value": recorded,
        "found_value": found, "opened_at": at or utc_now(),
    }
    new_id = insert(
        session,
        f"INSERT INTO discrepancy ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})", **fields,
    )
    record(session, "create", "discrepancy", new_id, after={"id": new_id} | fields)
    return new_id
