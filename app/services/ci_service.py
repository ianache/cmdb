"""Configuration items: attributes, life cycle, search and history."""
import json
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    HistoryUnavailableError,
    InvalidTransitionError,
    NotFoundError,
    OwnerRequiredError,
)
from app.schemas import CiFilters, CiInput, CiPatch, utc_now
from app.services.audit_service import record
from app.services.common import insert, require_row

TRANSITIONS = {
    "PLANNED": {"BUILD", "ACTIVE", "RETIRED"},
    "BUILD": {"ACTIVE", "RETIRED"},
    "ACTIVE": {"MAINTENANCE", "RETIRED"},
    "MAINTENANCE": {"ACTIVE", "RETIRED"},
    "RETIRED": {"PLANNED"},
}
OWNED_STAGES = {"ACTIVE", "MAINTENANCE"}  # stages a CI does not lose its owner in

_ATTRIBUTES = ("description", "environment", "criticality", "classification")
_FIELDS = ("id", "ci_type_id", "external_key", "name", "status", *_ATTRIBUTES)
_FROM = """
    FROM ci c
    JOIN ci_type t ON t.id = c.ci_type_id
    LEFT JOIN ci_responsibility o ON o.ci_id = c.id AND o.open_role = 'OWNER'
    LEFT JOIN party p ON p.id = o.party_id
"""
_INCOMPLETE = " OR ".join(["o.id IS NULL", "c.description = ''", *(f"c.{name} IS NULL" for name in _ATTRIBUTES)])


def _view(state: dict, ci_type: str, owner: dict | None) -> dict:
    """A CI as callers see it, with what nobody has filled in yet."""
    view = {name: state.get(name) for name in _FIELDS} | {"ci_type": ci_type, "owner": owner}
    return view | {"missing": [name for name in (*_ATTRIBUTES, "owner") if not view[name]]}


def _row_view(row) -> dict:
    owner = {"party_id": row["owner_id"], "name": row["owner_name"]} if row["owner_id"] else None
    return _view(row, row["ci_type"], owner)


def _select(where: str) -> str:
    columns = ", ".join(f"c.{name}" for name in _FIELDS)
    return f"SELECT {columns}, t.code AS ci_type, p.id AS owner_id, p.name AS owner_name {_FROM} WHERE {where}"


def _stored(session: Session, ci_id: int, lock: bool = False) -> dict:
    row = require_row(session, "ci", ci_id, lock=lock)
    return {name: row[name] for name in _FIELDS}


def get_ci(session: Session, ci_id: int, as_of: datetime | None = None) -> dict:
    if as_of is not None:
        return _view_at(session, ci_id, as_of)
    row = session.execute(text(_select("c.id = :id")), {"id": ci_id}).mappings().first()
    if not row:
        raise NotFoundError(f"ci id={ci_id} not found")
    return _row_view(row)


def create_ci(session: Session, payload: CiInput) -> dict:
    require_row(session, "ci_type", payload.ci_type_id)
    fields = payload.model_dump()
    new_id = insert(
        session, f"INSERT INTO ci ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})", **fields
    )
    record(session, "create", "ci", new_id, after=_stored(session, new_id))
    return get_ci(session, new_id)


def update_ci(session: Session, ci_id: int, payload: CiPatch) -> dict:
    before = _stored(session, ci_id, lock=True)
    changes = payload.model_dump(exclude_none=True)
    if (stage := changes.get("status", before["status"])) != before["status"]:
        _check_transition(session, ci_id, before["status"], stage)
    if changes:
        assignments = ", ".join(f"{name} = :{name}" for name in changes)
        session.execute(text(f"UPDATE ci SET {assignments} WHERE id = :id"), changes | {"id": ci_id})
    record(session, "update", "ci", ci_id, before, before | changes)
    return get_ci(session, ci_id)


def _check_transition(session: Session, ci_id: int, current: str, stage: str) -> None:
    allowed = TRANSITIONS[current]
    if stage not in allowed:
        raise InvalidTransitionError(f"From {current} a CI can only go to {', '.join(sorted(allowed))}")
    owner = text("SELECT 1 FROM ci_responsibility WHERE ci_id = :id AND open_role = 'OWNER'")
    if stage == "ACTIVE" and not session.execute(owner, {"id": ci_id}).first():
        raise OwnerRequiredError("Assign an OWNER before making the CI active")


def search_cis(session: Session, filters: CiFilters) -> dict:
    """By ascending id, so a page never repeats a CI."""
    where, values = ["TRUE"], {"limit": filters.limit + 1}
    for name in ("status", "environment", "criticality", "classification"):
        if value := getattr(filters, name):
            where.append(f"c.{name} = :{name}")
            values[name] = value
    if filters.ci_type:
        where.append("t.code = :ci_type")
        values["ci_type"] = filters.ci_type
    if filters.q:
        where.append("(c.name LIKE :q ESCAPE '!' OR c.external_key LIKE :q ESCAPE '!')")
        literal = filters.q.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        values["q"] = f"%{literal}%"
    if filters.party_id:
        role = " AND r.role = :role" if filters.responsible_role else ""
        where.append(
            "EXISTS (SELECT 1 FROM ci_responsibility r"
            f" WHERE r.ci_id = c.id AND r.party_id = :party AND r.thru_date IS NULL{role})"
        )
        values |= {"party": filters.party_id, "role": filters.responsible_role}
    if filters.incomplete is not None:
        where.append(f"({_INCOMPLETE})" if filters.incomplete else f"NOT ({_INCOMPLETE})")
    if filters.cursor:
        where.append("c.id > :cursor")
        values["cursor"] = filters.cursor
    sql = _select(" AND ".join(where)) + " ORDER BY c.id LIMIT :limit"
    items = [_row_view(row) for row in session.execute(text(sql), values).mappings()]
    more = len(items) > filters.limit
    items = items[:filters.limit]
    return {"items": items, "next_cursor": items[-1]["id"] if more else None}


def _view_at(session: Session, ci_id: int, as_of: datetime) -> dict:
    row = require_row(session, "ci", ci_id)
    ci_type = require_row(session, "ci_type", row["ci_type_id"])["code"]
    owner = session.execute(
        text(
            "SELECT p.id AS party_id, p.name FROM ci_responsibility r JOIN party p ON p.id = r.party_id"
            " WHERE r.ci_id = :id AND r.role = 'OWNER' AND r.from_date <= :at"
            " AND (r.thru_date IS NULL OR r.thru_date > :at)"
        ),
        {"id": ci_id, "at": as_of},
    ).mappings().first()
    return _view(_state_at(session, row, as_of), ci_type, dict(owner) if owner else None)


def _state_at(session: Session, row: dict, as_of: datetime) -> dict:
    """The audit trail holds the values before and after every change since it exists."""
    def event(condition: str):
        return session.execute(
            text(
                "SELECT action, before_json, after_json FROM audit_event"
                f" WHERE object_type = 'ci' AND object_id = :id AND {condition} LIMIT 1"
            ),
            {"id": str(row["id"]), "at": as_of},
        ).mappings().first()

    if last := event("occurred_at <= :at ORDER BY id DESC"):
        return json.loads(last["after_json"])
    following = event("occurred_at > :at ORDER BY id")
    if (following and following["action"] == "create") or as_of < row["created_at"]:
        raise NotFoundError(f"ci id={row['id']} did not exist at that time")
    audited_since = session.execute(text("SELECT MIN(occurred_at) FROM audit_event")).scalar()
    if as_of < (audited_since or utc_now()):
        raise HistoryUnavailableError("There is no record of the CI at that time: it is older than the audit trail")
    return json.loads(following["before_json"]) if following else row


def stages(session: Session, ci_ids: list[int], as_of: datetime | None = None) -> dict[int, str]:
    """The stage of each CI, now or at a time. Older than the audit trail, the first one known."""
    ids = bindparam("ids", expanding=True)
    rows = session.execute(text("SELECT id, status FROM ci WHERE id IN :ids").bindparams(ids), {"ids": ci_ids})
    found = dict(rows.all())
    if as_of is None or not ci_ids:
        return found
    first_known = "COALESCE(before_json->>'$.status', after_json->>'$.status')"  # nothing before a create
    for picked, value, condition in (("MIN", first_known, ">"), ("MAX", "after_json->>'$.status'", "<=")):
        rows = session.execute(
            text(
                f"SELECT CAST(object_id AS UNSIGNED), {value} FROM audit_event WHERE id IN ("
                f" SELECT {picked}(id) FROM audit_event WHERE object_type = 'ci' AND object_id IN :ids"
                f" AND occurred_at {condition} :at GROUP BY object_id) AND {value} IS NOT NULL"
            ).bindparams(ids),
            {"ids": [str(ci_id) for ci_id in ci_ids], "at": as_of},
        )
        found |= dict(rows.all())
    return found


def history(session: Session, ci_id: int, cursor: int | None, limit: int) -> dict:
    """Newest first. Who made each change is in the audit trail, which needs its own permission."""
    require_row(session, "ci", ci_id)
    rows = session.execute(
        text(
            "SELECT id, occurred_at, action, before_json, after_json, reason FROM audit_event"
            " WHERE object_type IN ('ci', 'ci_responsibility') AND object_id = :id"
            " AND (:cursor IS NULL OR id < :cursor) ORDER BY id DESC LIMIT :limit"
        ),
        {"id": str(ci_id), "cursor": cursor, "limit": limit + 1},
    ).mappings().all()
    items = [
        {
            "id": r["id"], "occurred_at": r["occurred_at"].isoformat(), "action": r["action"],
            "changes": _changes(json.loads(r["before_json"] or "{}"), json.loads(r["after_json"] or "{}")),
            "reason": r["reason"],
        }
        for r in rows[:limit]
    ]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}


def _changes(before: dict, after: dict) -> dict:
    return {
        name: {"from": before.get(name), "to": after.get(name)}
        for name in after if name != "id" and before.get(name) != after.get(name)
    }
