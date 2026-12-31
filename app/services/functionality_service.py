"""Functionalities, the CI each one is anchored to and their reusable decomposition, a DAG.

Anchors and edges have a period, which includes its first instant and not its last. An anchor
without a start is valid since before anybody recorded it.
"""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import DagCycleDetectedError, NotFoundError, TemporalOverlapError
from app.schemas import CloseEdgeRequest, FunctionalityInput, FunctionalityPatch, utc_now
from app.services import change_service
from app.services.audit_service import record
from app.services.common import insert, require_row

EDGE_AT = "e.from_date <= :at AND (e.thru_date IS NULL OR e.thru_date > :at)"
# The version before 0014 writes no period while it still runs, so without one the column counts.
ANCHORS_AT = """(
    SELECT f.id AS functionality_id, COALESCE(a.ci_id, f.anchor_ci_id) AS ci_id
    FROM functionality f
    LEFT JOIN functionality_anchor a ON a.functionality_id = f.id
      AND (a.from_date IS NULL OR a.from_date <= :at) AND (a.thru_date IS NULL OR a.thru_date > :at)
    WHERE a.id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM functionality_anchor x WHERE x.functionality_id = f.id)
)"""


def _not_in_the_future(moment: datetime | None) -> datetime:
    now = utc_now()
    if moment and moment > now:
        raise TemporalOverlapError("The date cannot be in the future")
    return moment or now


def create_functionality(session: Session, payload: FunctionalityInput) -> dict:
    change_service.check_ids(session, payload.anchor_ci_id)
    fields = payload.model_dump(exclude={"from_date"})
    start = _not_in_the_future(payload.from_date) if payload.from_date else None
    new_id = insert(
        session,
        "INSERT INTO functionality (code, name, description, anchor_ci_id)"
        " VALUES (:code, :name, :description, :anchor_ci_id)",
        **fields,
    )
    _anchor(session, new_id, payload.anchor_ci_id, start)
    created = {"id": new_id} | fields
    if start:
        created["from_date"] = start.isoformat()
    record(session, "create", "functionality", new_id, after=created)
    return created


def _anchor(session: Session, functionality_id: int, ci_id: int, start: datetime | None) -> None:
    insert(
        session,
        "INSERT INTO functionality_anchor (functionality_id, ci_id, from_date) VALUES (:id, :ci, :start)",
        id=functionality_id, ci=ci_id, start=start,
    )


def reanchor(session: Session, functionality_id: int, payload: FunctionalityPatch) -> dict:
    """Moves a functionality to another CI from a date on. The previous anchor stays in the past."""
    row = require_row(session, "functionality", functionality_id, lock=True)
    before = {name: row[name] for name in ("id", "code", "name", "description", "anchor_ci_id")}
    change_service.check_ids(session, before["anchor_ci_id"], payload.anchor_ci_id)
    after = before | {"anchor_ci_id": payload.anchor_ci_id}
    if after != before:
        start = _not_in_the_future(payload.from_date)
        current = text(
            "SELECT id, from_date FROM functionality_anchor WHERE functionality_id = :id AND is_open = 1 FOR UPDATE"
        )
        if not (last := session.execute(current, {"id": functionality_id}).first()):
            _anchor(session, functionality_id, before["anchor_ci_id"], None)
            last = session.execute(current, {"id": functionality_id}).one()
        if last.from_date and start <= last.from_date:
            raise TemporalOverlapError(f"It is anchored to its current CI since {last.from_date.isoformat()}")
        session.execute(
            text("UPDATE functionality_anchor SET thru_date = :at WHERE id = :id"), {"at": start, "id": last.id}
        )
        _anchor(session, functionality_id, payload.anchor_ci_id, start)
        session.execute(
            text("UPDATE functionality SET anchor_ci_id = :ci WHERE id = :id"),
            {"ci": payload.anchor_ci_id, "id": functionality_id},
        )
        after["from_date"] = start.isoformat()
    record(session, "update", "functionality", functionality_id, before, after)
    return after


def _walk(session: Session, functionality_id: int, direction: str, valid: str, at: datetime) -> list[dict]:
    source, target = (
        ("child_functionality_id", "parent_functionality_id")
        if direction == "ancestors"
        else ("parent_functionality_id", "child_functionality_id")
    )
    rows = session.execute(
        text(f"""
            WITH RECURSIVE walk (id) AS (
                SELECT e.{target} FROM functionality_edge e WHERE e.{source} = :id AND {valid}
                UNION
                SELECT e.{target} FROM functionality_edge e JOIN walk w ON e.{source} = w.id WHERE {valid}
            )
            SELECT f.id, f.code, f.name, a.ci_id AS anchor_ci_id
            FROM walk w JOIN functionality f ON f.id = w.id
            LEFT JOIN {ANCHORS_AT} a ON a.functionality_id = f.id
            ORDER BY f.code
        """),
        {"id": functionality_id, "at": at},
    ).mappings()
    return [dict(r) for r in rows]


def ancestors(session: Session, functionality_id: int, as_of: datetime | None = None) -> list[dict]:
    require_row(session, "functionality", functionality_id)
    return _walk(session, functionality_id, "ancestors", EDGE_AT, as_of or utc_now())


def descendants(session: Session, functionality_id: int, as_of: datetime | None = None) -> list[dict]:
    require_row(session, "functionality", functionality_id)
    return _walk(session, functionality_id, "descendants", EDGE_AT, as_of or utc_now())


def _lock_dag(session: Session) -> None:
    session.execute(text("SELECT id FROM dag_lock WHERE id = 1 FOR UPDATE"))


def link_edge(session: Session, parent_id: int, child_id: int, from_date: datetime | None = None) -> dict:
    _lock_dag(session)
    require_row(session, "functionality", parent_id)
    require_row(session, "functionality", child_id)
    start = _not_in_the_future(from_date)
    # Every edge valid at some moment since then, even if not all at once: it may refuse an edge with a
    # past date that makes no cycle, but never lets one in.
    since = "(e.thru_date IS NULL OR e.thru_date > :at)"
    below = [] if parent_id == child_id else _walk(session, child_id, "descendants", since, start)
    if parent_id == child_id or any(f["id"] == parent_id for f in below):
        raise DagCycleDetectedError(f"Edge {parent_id} -> {child_id} would create a cycle")
    pair = {"p": parent_id, "c": child_id}
    until = session.execute(
        text(
            "SELECT MAX(thru_date) FROM functionality_edge"
            " WHERE parent_functionality_id = :p AND child_functionality_id = :c"
        ),
        pair,
    ).scalar()
    if until and start < until:
        raise TemporalOverlapError(f"They were already linked until {until.isoformat()}")
    insert(
        session,
        "INSERT INTO functionality_edge (parent_functionality_id, child_functionality_id, from_date)"
        " VALUES (:p, :c, :start)",
        **pair, start=start,
    )
    edge = {
        "parent_functionality_id": parent_id, "child_functionality_id": child_id, "from_date": start.isoformat()
    }
    record(session, "link_child", "functionality", parent_id, after=edge)
    return edge


def close_edge(session: Session, parent_id: int, child_id: int, payload: CloseEdgeRequest) -> dict:
    _lock_dag(session)
    edge = session.execute(
        text(
            "SELECT id, from_date FROM functionality_edge WHERE parent_functionality_id = :p"
            " AND child_functionality_id = :c AND is_open = 1 FOR UPDATE"
        ),
        {"p": parent_id, "c": child_id},
    ).first()
    if not edge:
        raise NotFoundError(f"Functionality {child_id} is not part of {parent_id}")
    end = _not_in_the_future(payload.thru_date)
    if end <= edge.from_date:
        raise TemporalOverlapError(f"They are linked since {edge.from_date.isoformat()}")
    session.execute(text("UPDATE functionality_edge SET thru_date = :at WHERE id = :id"), {"at": end, "id": edge.id})
    before = {
        "parent_functionality_id": parent_id, "child_functionality_id": child_id,
        "from_date": edge.from_date.isoformat(), "thru_date": None,
    }
    after = before | {"thru_date": end.isoformat()}
    record(session, "unlink_child", "functionality", parent_id, before, after)
    return after
