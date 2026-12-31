"""What services offer, and the catalogue users see."""
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import InvalidTransitionError, NotAServiceError
from app.schemas import OfferingInput, OfferingPatch, OfferingStatus
from app.services import change_service
from app.services.audit_service import record
from app.services.common import insert, require_row

TRANSITIONS = {"DRAFT": {"PUBLISHED", "RETIRED"}, "PUBLISHED": {"DRAFT", "RETIRED"}, "RETIRED": {"DRAFT"}}
_FIELDS = (
    "id", "service_ci_id", "code", "name", "description", "availability_target", "support_hours",
    "resolution_minutes", "status",
)
_COLUMNS = ", ".join(f"o.{name}" for name in _FIELDS)


def _view(row) -> dict:
    return {name: row[name] for name in _FIELDS} | {"availability_target": float(row["availability_target"])}


def create_offering(session: Session, payload: OfferingInput) -> dict:
    ci = require_row(session, "ci", payload.service_ci_id, lock=True)
    if not require_row(session, "ci_type", ci["ci_type_id"])["is_service"]:
        raise NotAServiceError(f"ci id={ci['id']} is not a service")
    change_service.check(session, ci)
    fields = payload.model_dump()
    new_id = insert(
        session,
        f"INSERT INTO service_offering ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})",
        **fields,
    )
    created = _view(require_row(session, "service_offering", new_id))
    record(session, "create", "service_offering", new_id, after=created)
    return created


def update_offering(session: Session, offering_id: int, payload: OfferingPatch) -> dict:
    before = _view(require_row(session, "service_offering", offering_id, lock=True))
    change_service.check_ids(session, before["service_ci_id"])
    changes = payload.model_dump(exclude_none=True)
    status = changes.get("status", before["status"])
    if status != before["status"] and status not in TRANSITIONS[before["status"]]:
        allowed = ", ".join(sorted(TRANSITIONS[before["status"]]))
        raise InvalidTransitionError(f"From {before['status']} an offering can only go to {allowed}")
    if changes:
        assignments = ", ".join(f"{name} = :{name}" for name in changes)
        session.execute(
            text(f"UPDATE service_offering SET {assignments} WHERE id = :id"), changes | {"id": offering_id}
        )
    after = _view(require_row(session, "service_offering", offering_id))
    record(session, "update", "service_offering", offering_id, before, after)
    return after


def list_offerings(session: Session, service_ci_id: int | None, status: OfferingStatus | None) -> list[dict]:
    rows = session.execute(
        text(
            f"SELECT {_COLUMNS} FROM service_offering o WHERE (:ci IS NULL OR o.service_ci_id = :ci)"
            " AND (:status IS NULL OR o.status = :status) ORDER BY o.code"
        ),
        {"ci": service_ci_id, "status": status},
    ).mappings()
    return [_view(row) for row in rows]


def published(session: Session, service_ci_ids: list[int]) -> dict[int, list[dict]]:
    found: dict[int, list[dict]] = {ci_id: [] for ci_id in service_ci_ids}
    if service_ci_ids:
        query = text(
            f"SELECT {_COLUMNS} FROM service_offering o WHERE o.service_ci_id IN :ids AND o.status = 'PUBLISHED'"
            " ORDER BY o.code"
        ).bindparams(bindparam("ids", expanding=True))
        for row in session.execute(query, {"ids": service_ci_ids}).mappings():
            found[row["service_ci_id"]].append(_view(row))
    return found


def service_catalog(session: Session) -> list[dict]:
    """Published offerings of active services, by service."""
    services = session.execute(
        text(
            "SELECT c.id AS ci_id, c.external_key, c.name, c.description, t.code AS ci_type FROM ci c"
            " JOIN ci_type t ON t.id = c.ci_type_id WHERE t.is_service = 1 AND c.status = 'ACTIVE'"
            " ORDER BY c.name, c.id"
        )
    ).mappings().all()
    offerings = published(session, [s["ci_id"] for s in services])
    return [dict(s) | {"offerings": offerings[s["ci_id"]]} for s in services if offerings[s["ci_id"]]]
