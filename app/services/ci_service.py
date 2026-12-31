"""Configuration items: attributes, life cycle, search and history."""
import json
from datetime import datetime, timedelta

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    HistoryUnavailableError,
    InvalidTransitionError,
    NotFoundError,
    OwnerRequiredError,
)
from app.schemas import CiCriteria, CiFilters, CiInput, CiPatch, IndicatorGroup, utc_now
from app.services import change_service, provenance_service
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
FIELDS = ("id", "ci_type_id", "external_key", "name", "status", *_ATTRIBUTES)
_FROM = """
    FROM ci c
    JOIN ci_type t ON t.id = c.ci_type_id
    LEFT JOIN ci_responsibility o ON o.ci_id = c.id AND o.open_role = 'OWNER'
    LEFT JOIN party p ON p.id = o.party_id
"""
_LAST_VERIFIED = "(SELECT MAX(v.verified_at) FROM ci_verification v WHERE v.ci_id = c.id AND v.verified_at <= :now)"
# A CI without criticality gets the time of a LOW one.
_DAYS = "(SELECT days FROM verification_policy WHERE criticality = COALESCE({}, 'LOW'))"
_OVERDUE = f"""(c.status IN ('ACTIVE', 'MAINTENANCE')
    AND COALESCE({_LAST_VERIFIED} + INTERVAL {_DAYS.format('c.criticality')} DAY < :now, TRUE))"""
_INCOMPLETE = " OR ".join(["o.id IS NULL", "c.description = ''", *(f"c.{name} IS NULL" for name in _ATTRIBUTES)])
_LEVELS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED")
_LEVEL = f"FIELD({{}}.classification, {', '.join(map(repr, _LEVELS))})"  # 0 without one
# The data `d` that a CI handles at `:now`, retired or not.
_DATA = """
    FROM rel_role h
    JOIN rel_type y ON y.id = h.rel_type_id AND y.handles_data = 1
    JOIN rel l ON l.id = h.rel_id AND l.from_date <= :now AND (l.thru_date IS NULL OR l.thru_date > :now)
    JOIN rel_role i ON i.rel_id = h.rel_id AND i.role_slot = 2
    JOIN ci d ON d.id = i.ci_id
    WHERE h.role_slot = 1 AND h.ci_id = {}
"""
_DATA_LEVEL = f"(SELECT MAX({_LEVEL.format('d')}) {_DATA.format('c.id')} AND d.status <> 'RETIRED')"
# What each filter of a search looks for. All of them are true or false, never null.
_FLAGS = {
    "overdue": _OVERDUE,
    "in_use": "c.status IN ('ACTIVE', 'MAINTENANCE')",
    "owned": "o.id IS NOT NULL",
    "discrepant": "EXISTS (SELECT 1 FROM discrepancy x WHERE x.ci_id = c.id AND x.resolved_at IS NULL)",
    "covered": """EXISTS (
        SELECT 1 FROM agreement_ci k JOIN agreement a ON a.id = k.agreement_id
        WHERE k.ci_id = c.id AND k.thru_date IS NULL
          AND a.start_date <= DATE(:now) AND (a.end_date IS NULL OR a.end_date >= DATE(:now)))""",
    "underclassified": f"(c.status <> 'RETIRED' AND COALESCE({_DATA_LEVEL} > {_LEVEL.format('c')}, FALSE))",
}


def _rank(classification: str | None) -> int:
    return _LEVELS.index(classification) + 1 if classification else 0


def _view(
    state: dict, ci_type: str, owner: dict | None, verified: datetime | None, days: int, data_level: int, now: datetime
) -> dict:
    """A CI as callers see it, with what nobody has filled in yet."""
    view = {name: state.get(name) for name in FIELDS} | {"ci_type": ci_type, "owner": owner}
    deadline = verified + timedelta(days=days) if verified and view["status"] in OWNED_STAGES else None
    return view | {
        "missing": [name for name in (*_ATTRIBUTES, "owner") if not view[name]],
        "last_verified_at": verified and verified.isoformat(),
        "verify_by": deadline and deadline.isoformat(),
        "overdue": view["status"] in OWNED_STAGES and (deadline is None or deadline < now),
        "data_classification": _LEVELS[data_level - 1] if data_level else None,
        "underclassified": view["status"] != "RETIRED" and data_level > _rank(view["classification"]),
    }


def _row_view(row, now: datetime) -> dict:
    owner = {"party_id": row["owner_id"], "name": row["owner_name"]} if row["owner_id"] else None
    return _view(row, row["ci_type"], owner, row["last_verified_at"], row["days"], row["data_level"] or 0, now)


def _select(where: str) -> str:
    columns = ", ".join(f"c.{name}" for name in FIELDS)
    return (
        f"SELECT {columns}, t.code AS ci_type, p.id AS owner_id, p.name AS owner_name,"
        f" {_LAST_VERIFIED} AS last_verified_at, {_DAYS.format('c.criticality')} AS days,"
        f" {_DATA_LEVEL} AS data_level {_FROM} WHERE {where}"
    )


def stored(session: Session, ci_id: int, lock: bool = False) -> dict:
    row = require_row(session, "ci", ci_id, lock=lock)
    return {name: row[name] for name in FIELDS}


def get_ci(session: Session, ci_id: int, as_of: datetime | None = None) -> dict:
    if as_of is not None:
        return _view_at(session, ci_id, as_of)
    now = utc_now()
    row = session.execute(text(_select("c.id = :id")), {"id": ci_id, "now": now}).mappings().first()
    if not row:
        raise NotFoundError(f"ci id={ci_id} not found")
    return _row_view(row, now)


def create_ci(session: Session, payload: CiInput) -> dict:
    require_row(session, "ci_type", payload.ci_type_id)
    return get_ci(session, insert_ci(session, payload.model_dump())["id"])


def insert_ci(session: Session, fields: dict, source: dict | None = None) -> dict:
    """`source` is the one that a load brings; without it, a person wrote the CI."""
    new_id = insert(
        session, f"INSERT INTO ci ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})", **fields
    )
    created = stored(session, new_id)
    change_service.check(session, created)
    record(session, "create", "ci", new_id, after=created | _said_by(source))
    if source:
        values = {name: fields[name] for name in ("name", *_ATTRIBUTES) if fields.get(name)}
        provenance_service.written(session, new_id, values, source["id"])
    return created


def write_ci(session: Session, before: dict, changes: dict, source: dict | None = None) -> None:
    """`before` is the CI as stored, already locked."""
    after = before | changes
    change_service.check(session, before, after)
    if changes:
        assignments = ", ".join(f"{name} = :{name}" for name in changes)
        session.execute(text(f"UPDATE ci SET {assignments} WHERE id = :id"), changes | {"id": before["id"]})
    record(session, "update", "ci", before["id"], before, after | _said_by(source))
    values = {name: value for name, value in changes.items() if name != "status" and value != before[name]}
    provenance_service.written(
        session, before["id"], values, source["id"] if source else provenance_service.manual_id(session)
    )


def _said_by(source: dict | None) -> dict:
    return {"source": source["code"]} if source else {}


def update_ci(session: Session, ci_id: int, payload: CiPatch) -> dict:
    before = stored(session, ci_id, lock=True)
    changes = payload.model_dump(exclude_none=True)
    if (stage := changes.get("status", before["status"])) != before["status"]:
        _check_transition(session, ci_id, before["status"], stage)
    write_ci(session, before, changes)
    return get_ci(session, ci_id)


def _check_transition(session: Session, ci_id: int, current: str, stage: str) -> None:
    allowed = TRANSITIONS[current]
    if stage not in allowed:
        raise InvalidTransitionError(f"From {current} a CI can only go to {', '.join(sorted(allowed))}")
    owner = text("SELECT 1 FROM ci_responsibility WHERE ci_id = :id AND open_role = 'OWNER'")
    if stage == "ACTIVE" and not session.execute(owner, {"id": ci_id}).first():
        raise OwnerRequiredError("Assign an OWNER before making the CI active")


def answered_by(role: str | None) -> str:
    """The CI `c` has `:party` as a responsible, in any role or in `:role`."""
    only = " AND r.role = :role" if role else ""
    return (
        "EXISTS (SELECT 1 FROM ci_responsibility r"
        f" WHERE r.ci_id = c.id AND r.party_id = :party AND r.thru_date IS NULL{only})"
    )


def _where(filters: CiCriteria) -> tuple[list[str], dict]:
    where, values = ["TRUE"], {}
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
        where.append(answered_by(filters.responsible_role))
        values |= {"party": filters.party_id, "role": filters.responsible_role}
    if filters.incomplete is not None:
        where.append(f"({_INCOMPLETE})" if filters.incomplete else f"NOT ({_INCOMPLETE})")
    return where, values


def matching(session: Session, filters: CiCriteria, limit: int) -> list[int]:
    where, values = _where(filters)
    sql = f"SELECT c.id {_FROM} WHERE {' AND '.join(where)} ORDER BY c.id LIMIT :limit"
    return list(session.execute(text(sql), values | {"limit": limit}).scalars())


def search_cis(session: Session, filters: CiFilters) -> dict:
    """By ascending id, so a page never repeats a CI."""
    where, values = _where(filters)
    now = utc_now()
    values |= {"limit": filters.limit + 1, "now": now}
    for name, condition in _FLAGS.items():
        if (wanted := getattr(filters, name)) is not None:
            where.append(condition if wanted else f"NOT ({condition})")
    if filters.agreement_id:
        where.append(
            "EXISTS (SELECT 1 FROM agreement_ci k"
            " WHERE k.ci_id = c.id AND k.agreement_id = :agreement AND k.thru_date IS NULL)"
        )
        values["agreement"] = filters.agreement_id
    if filters.cursor:
        where.append("c.id > :cursor")
        values["cursor"] = filters.cursor
    sql = _select(" AND ".join(where)) + " ORDER BY c.id LIMIT :limit"
    items = [_row_view(row, now) for row in session.execute(text(sql), values).mappings()]
    more = len(items) > filters.limit
    items = items[:filters.limit]
    return {"items": items, "next_cursor": items[-1]["id"] if more else None}


def information(session: Session, ci_id: int) -> list[dict]:
    """The data that the CI handles now."""
    require_row(session, "ci", ci_id)
    rows = session.execute(
        text(f"SELECT DISTINCT d.id, d.external_key, d.name, d.classification {_DATA.format(':ci')}"
             " AND d.status <> 'RETIRED' ORDER BY d.id"),
        {"ci": ci_id, "now": utc_now()},
    ).mappings()
    return [dict(row) for row in rows]


def quality_counts(session: Session, group_by: IndicatorGroup | None) -> list[dict]:
    """How many CIs in use fail each check, with the conditions of a search."""
    keys = {"ci_type": "t.code AS ci_type", "owner": "p.id AS owner_id, p.name AS owner_name"}
    order = {"ci_type": "t.code", "owner": "p.id, p.name"}
    # Checked: somebody has compared it with reality.
    checked = f"{_FLAGS['discrepant']} OR EXISTS (SELECT 1 FROM ci_verification v WHERE v.ci_id = c.id)"
    counts = {
        "checked": checked, "incomplete": _INCOMPLETE, "discrepant": _FLAGS["discrepant"], "overdue": _OVERDUE,
    }
    columns = [f"CAST(COALESCE(SUM({sql}), 0) AS SIGNED) AS {name}" for name, sql in counts.items()]
    columns = ", ".join([*([keys[group_by]] if group_by else []), "COUNT(*) AS in_use", *columns])
    tail = f" GROUP BY {order[group_by]} ORDER BY {order[group_by]}" if group_by else ""
    rows = session.execute(text(f"SELECT {columns} {_FROM} WHERE {_FLAGS['in_use']}{tail}"), {"now": utc_now()})
    return [dict(row) for row in rows.mappings()]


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
    state = _state_at(session, row, as_of)
    verified, days = session.execute(
        text(
            "SELECT (SELECT MAX(verified_at) FROM ci_verification WHERE ci_id = :id AND verified_at <= :at),"
            f" {_DAYS.format(':criticality')}"
        ),
        {"id": ci_id, "at": as_of, "criticality": state.get("criticality")},
    ).one()
    level = _data_level_at(session, ci_id, as_of)
    return _view(state, ci_type, dict(owner) if owner else None, verified, days, level, as_of)


def _data_level_at(session: Session, ci_id: int, as_of: datetime) -> int:
    """How the data was then. If that is not known, as it is now: a relation can be older than the record of it."""
    levels = [0]
    rows = session.execute(text(f"SELECT DISTINCT d.* {_DATA.format(':ci')}"), {"ci": ci_id, "now": as_of})
    for row in rows.mappings().all():
        try:
            data = _state_at(session, dict(row), as_of)
        except (NotFoundError, HistoryUnavailableError):
            data = row
        if data["status"] != "RETIRED":
            levels.append(_rank(data.get("classification")))
    return max(levels)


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
            "SELECT id, occurred_at, action, before_json, after_json, reason, change_ref FROM audit_event"
            " WHERE object_type IN ('ci', 'ci_responsibility', 'ci_agreement') AND object_id = :id"
            " AND (:cursor IS NULL OR id < :cursor) ORDER BY id DESC LIMIT :limit"
        ),
        {"id": str(ci_id), "cursor": cursor, "limit": limit + 1},
    ).mappings().all()
    items = [
        {
            "source": json.loads(r["after_json"] or "{}").get("source"),
            "id": r["id"], "occurred_at": r["occurred_at"].isoformat(), "action": r["action"],
            "changes": differences(json.loads(r["before_json"] or "{}"), json.loads(r["after_json"] or "{}")),
            "reason": r["reason"], "change_ref": r["change_ref"],
        }
        for r in rows[:limit]
    ]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}


def differences(before: dict, after: dict) -> dict:
    return {
        name: {"from": before.get(name), "to": after.get(name)}
        for name in after if name not in ("id", "source") and before.get(name) != after.get(name)
    }
