"""People, teams and suppliers, and what they answer for. One holder per role and CI at a time.

A period includes its first instant and not its last, so there is exactly one holder at the moment
of a handover.
"""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    NotFoundError,
    OwnerRequiredError,
    PartyInactiveError,
    PartyInUseError,
    PartyKindError,
    TemporalOverlapError,
)
from app.schemas import CloseResponsibleRequest, PartyInput, PartyPatch, ResponsibleInput, utc_now
from app.services import change_service
from app.services.audit_service import record
from app.services.ci_service import OWNED_STAGES
from app.services.common import insert, require_row

_PARTY = ("id", "kind", "external_key", "name", "is_active")


def _party(session: Session, party_id: int, lock: bool = False) -> dict:
    row = require_row(session, "party", party_id, lock=lock)
    return {name: row[name] for name in _PARTY} | {"is_active": bool(row["is_active"])}


def create_party(session: Session, payload: PartyInput) -> dict:
    new_id = insert(
        session, "INSERT INTO party (kind, external_key, name) VALUES (:kind, :external_key, :name)",
        **payload.model_dump(),
    )
    created = _party(session, new_id)
    record(session, "create", "party", new_id, after=created)
    return created


def list_parties(session: Session, kind: str | None, include_inactive: bool) -> list[dict]:
    rows = session.execute(
        text(
            f"SELECT {', '.join(_PARTY)} FROM party WHERE (:kind IS NULL OR kind = :kind)"
            " AND (:all OR is_active = 1) ORDER BY name, id"
        ),
        {"kind": kind, "all": include_inactive},
    ).mappings()
    return [dict(row) | {"is_active": bool(row["is_active"])} for row in rows]


def update_party(session: Session, party_id: int, payload: PartyPatch) -> dict:
    before = _party(session, party_id, lock=True)
    after = before | payload.model_dump(exclude_none=True)
    if before["is_active"] and not after["is_active"]:
        held = session.execute(
            text("SELECT COUNT(*) FROM ci_responsibility WHERE party_id = :id AND thru_date IS NULL"), {"id": party_id}
        ).scalar_one()
        if held:
            raise PartyInUseError(f"Still answers for CIs in {held} roles: hand them over first")
        agreements = session.execute(
            text(
                "SELECT COUNT(*) FROM agreement"
                " WHERE supplier_id = :id AND (end_date IS NULL OR end_date >= UTC_DATE())"
            ),
            {"id": party_id},
        ).scalar_one()
        if agreements:
            raise PartyInUseError(f"Still has {agreements} agreements that have not ended")
    session.execute(text("UPDATE party SET name = :name, is_active = :is_active WHERE id = :id"), after)
    record(session, "update", "party", party_id, before, after)
    return after


def _last(session: Session, ci_id: int, role: str) -> dict | None:
    row = session.execute(
        text(
            "SELECT r.id, r.party_id, p.name, r.from_date, r.thru_date FROM ci_responsibility r"
            " JOIN party p ON p.id = r.party_id WHERE r.ci_id = :ci AND r.role = :role"
            " ORDER BY r.from_date DESC LIMIT 1"
        ),
        {"ci": ci_id, "role": role},
    ).mappings().first()
    return dict(row) if row else None


def _summary(holder: dict | None) -> dict | None:
    return holder and {
        "party_id": holder["party_id"], "name": holder["name"], "from_date": holder["from_date"].isoformat()
    }


def _not_in_the_future(moment: datetime | None) -> datetime:
    now = utc_now()
    if moment and moment > now:
        raise TemporalOverlapError("The date cannot be in the future")
    return moment or now


def _close(session: Session, holder: dict, moment: datetime) -> None:
    if moment <= holder["from_date"]:
        raise TemporalOverlapError(f"{holder['name']} holds the role since {holder['from_date'].isoformat()}")
    session.execute(
        text("UPDATE ci_responsibility SET thru_date = :at WHERE id = :id"), {"at": moment, "id": holder["id"]}
    )


def assign(session: Session, ci_id: int, payload: ResponsibleInput) -> dict:
    """Gives a role to a party, taking it from whoever has it."""
    change_service.check(session, require_row(session, "ci", ci_id, lock=True))
    party = _party(session, payload.party_id, lock=True)
    if not party["is_active"]:
        raise PartyInactiveError(f"{party['name']} is not active")
    if payload.role == "OWNER" and party["kind"] == "SUPPLIER":
        raise PartyKindError("A supplier can support a CI or keep it, but its owner is a person or a team")
    start = _not_in_the_future(payload.from_date)
    last = _last(session, ci_id, payload.role)
    current = last if last and last["thru_date"] is None else None
    if current:
        _close(session, current, start)
    elif last and start < last["thru_date"]:
        raise TemporalOverlapError(f"{last['name']} held the role until {last['thru_date'].isoformat()}")
    insert(
        session,
        "INSERT INTO ci_responsibility (ci_id, role, party_id, from_date) VALUES (:ci, :role, :party, :start)",
        ci=ci_id, role=payload.role, party=party["id"], start=start,
    )
    holder = {"party_id": party["id"], "name": party["name"], "from_date": start}
    record(session, "assign_responsible", "ci_responsibility", ci_id,
           {payload.role: _summary(current)}, {payload.role: _summary(holder)})
    return {"ci_id": ci_id, "role": payload.role} | _summary(holder) | {"thru_date": None}


def close(session: Session, ci_id: int, role: str, payload: CloseResponsibleRequest) -> dict:
    ci = require_row(session, "ci", ci_id, lock=True)
    holder = _last(session, ci_id, role)
    if not holder or holder["thru_date"] is not None:
        raise NotFoundError(f"ci id={ci_id} has no {role}")
    if role == "OWNER" and ci["status"] in OWNED_STAGES:
        raise OwnerRequiredError(f"A CI in {ci['status']} keeps its owner: assign another one instead")
    change_service.check(session, ci)
    end = _not_in_the_future(payload.thru_date)
    _close(session, holder, end)
    record(session, "close_responsible", "ci_responsibility", ci_id, {role: _summary(holder)}, {role: None})
    return {"ci_id": ci_id, "role": role} | _summary(holder) | {"thru_date": end.isoformat()}


def responsibles(session: Session, ci_id: int, as_of: datetime | None) -> list[dict]:
    require_row(session, "ci", ci_id)
    rows = session.execute(
        text(
            "SELECT r.role, r.party_id, p.kind, p.name, r.from_date, r.thru_date FROM ci_responsibility r"
            " JOIN party p ON p.id = r.party_id WHERE r.ci_id = :ci AND r.from_date <= :at"
            " AND (r.thru_date IS NULL OR r.thru_date > :at) ORDER BY r.role"
        ),
        {"ci": ci_id, "at": as_of or utc_now()},
    ).mappings()
    return [
        dict(r) | {"from_date": r["from_date"].isoformat(), "thru_date": r["thru_date"] and r["thru_date"].isoformat()}
        for r in rows
    ]
