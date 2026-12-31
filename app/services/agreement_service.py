"""Agreements with suppliers and the CIs they cover.

Their dates are whole days, in UTC, and both ends count. Without an end, an agreement is indefinite.
"""
from datetime import date, timedelta

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import NotFoundError, PartyInactiveError, PartyKindError, TemporalOverlapError
from app.schemas import AgreementFilters, AgreementInput, AgreementPatch, CoverInput, utc_now
from app.services import change_service
from app.services.audit_service import record
from app.services.common import insert, require_row

_FIELDS = ("id", "code", "name", "supplier_id", "start_date", "end_date")
_STATUS = {
    "UPCOMING": "a.start_date > :today",
    "ACTIVE": "a.start_date <= :today AND COALESCE(a.end_date >= :today, TRUE)",
    "EXPIRED": "COALESCE(a.end_date < :today, FALSE)",
}
_SELECT = """
    SELECT a.*, p.name AS supplier,
      (SELECT COUNT(*) FROM agreement_ci k WHERE k.agreement_id = a.id AND k.thru_date IS NULL) AS cis
    FROM agreement a JOIN party p ON p.id = a.supplier_id
"""


def _today() -> date:
    return utc_now().date()


def _view(row) -> dict:
    start, end, today = row["start_date"], row["end_date"], _today()
    status = "UPCOMING" if start > today else "EXPIRED" if end and end < today else "ACTIVE"
    return {
        "id": row["id"], "code": row["code"], "name": row["name"],
        "supplier": {"party_id": row["supplier_id"], "name": row["supplier"]},
        "start_date": start.isoformat(), "end_date": end and end.isoformat(), "status": status, "cis": row["cis"],
    }


def get(session: Session, agreement_id: int) -> dict:
    row = session.execute(text(f"{_SELECT} WHERE a.id = :id"), {"id": agreement_id}).mappings().first()
    if not row:
        raise NotFoundError(f"agreement id={agreement_id} not found")
    return _view(row)


def _check(session: Session, fields: dict) -> None:
    start, end = fields["start_date"], fields["end_date"]
    if end and end < start:
        raise TemporalOverlapError("It cannot end before it starts")
    if end and end < _today():
        return  # a record of the past can be with a supplier that is no longer active
    supplier = require_row(session, "party", fields["supplier_id"], lock=True)
    if supplier["kind"] != "SUPPLIER":
        raise PartyKindError(f"{supplier['name']} is a {supplier['kind']}, not a SUPPLIER")
    if not supplier["is_active"]:
        raise PartyInactiveError(f"{supplier['name']} is not active")


def create(session: Session, payload: AgreementInput) -> dict:
    fields = payload.model_dump()
    _check(session, fields)
    new_id = insert(
        session,
        "INSERT INTO agreement (code, name, supplier_id, start_date, end_date)"
        " VALUES (:code, :name, :supplier_id, :start_date, :end_date)",
        **fields,
    )
    record(session, "create", "agreement", new_id, after={"id": new_id} | fields)
    return get(session, new_id)


def update(session: Session, agreement_id: int, payload: AgreementPatch) -> dict:
    row = require_row(session, "agreement", agreement_id, lock=True)
    before = {name: row[name] for name in _FIELDS}
    changes = payload.model_dump(exclude_none=True)
    after = before | changes
    if changes.keys() - {"name"}:
        _check(session, after)
    session.execute(
        text("UPDATE agreement SET name = :name, start_date = :start_date, end_date = :end_date WHERE id = :id"), after
    )
    record(session, "update", "agreement", agreement_id, before, after)
    return get(session, agreement_id)


def search(session: Session, filters: AgreementFilters) -> dict:
    """By ascending id."""
    today = _today()
    where, values = ["TRUE"], {"today": today, "limit": filters.limit + 1}
    if filters.status:
        where.append(_STATUS[filters.status])
    if filters.expires_within_days is not None:
        where.append("a.end_date BETWEEN :today AND :until")
        values["until"] = today + timedelta(days=filters.expires_within_days)
    for name, condition in (
        ("supplier_id", "a.supplier_id = :supplier_id"),
        ("ci_id", "EXISTS (SELECT 1 FROM agreement_ci k WHERE k.agreement_id = a.id AND k.ci_id = :ci_id"
                  " AND k.thru_date IS NULL)"),
        ("cursor", "a.id > :cursor"),
    ):
        if value := getattr(filters, name):
            where.append(condition)
            values[name] = value
    rows = session.execute(
        text(f"{_SELECT} WHERE {' AND '.join(where)} ORDER BY a.id LIMIT :limit"), values
    ).mappings().all()
    items = [_view(row) for row in rows[:filters.limit]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > filters.limit else None}


def cover(session: Session, agreement_id: int, payload: CoverInput) -> dict:
    """Leaves alone the CIs it already covers."""
    agreement = require_row(session, "agreement", agreement_id)
    ci_ids = sorted(set(payload.ci_ids))
    change_service.check_ids(session, *ci_ids)
    covered = set(session.execute(
        text("SELECT ci_id FROM agreement_ci WHERE agreement_id = :id AND thru_date IS NULL AND ci_id IN :ids")
        .bindparams(bindparam("ids", expanding=True)),
        {"id": agreement_id, "ids": ci_ids},
    ).scalars())
    added = [ci_id for ci_id in ci_ids if ci_id not in covered]
    now = utc_now()
    for ci_id in added:
        insert(
            session, "INSERT INTO agreement_ci (agreement_id, ci_id, from_date) VALUES (:id, :ci, :now)",
            id=agreement_id, ci=ci_id, now=now,
        )
        record(session, "cover", "ci_agreement", ci_id, {"agreement": None}, {"agreement": agreement["code"]})
    record(session, "cover", "agreement", agreement_id, after={"added": added})
    return get(session, agreement_id) | {"added": added}


def uncover(session: Session, agreement_id: int, ci_id: int) -> dict:
    agreement = require_row(session, "agreement", agreement_id)
    change_service.check_ids(session, ci_id)
    closed = session.execute(
        text(
            "UPDATE agreement_ci SET thru_date = :now"
            " WHERE agreement_id = :id AND ci_id = :ci AND thru_date IS NULL"
        ),
        {"id": agreement_id, "ci": ci_id, "now": utc_now()},
    ).rowcount
    if not closed:
        raise NotFoundError(f"agreement id={agreement_id} does not cover ci id={ci_id}")
    record(session, "uncover", "ci_agreement", ci_id, {"agreement": agreement["code"]}, {"agreement": None})
    return get(session, agreement_id)
