"""Functionalities and their reusable decomposition, a DAG."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import DagCycleDetectedError
from app.schemas import FunctionalityInput
from app.services.audit_service import record
from app.services.common import insert, require_row


def create_functionality(session: Session, payload: FunctionalityInput) -> dict:
    require_row(session, "ci", payload.anchor_ci_id)
    new_id = insert(
        session,
        "INSERT INTO functionality (code, name, description, anchor_ci_id)"
        " VALUES (:code, :name, :description, :anchor_ci_id)",
        **payload.model_dump(),
    )
    created = {"id": new_id} | payload.model_dump()
    record(session, "create", "functionality", new_id, after=created)
    return created


def _walk(session: Session, functionality_id: int, direction: str) -> list[dict]:
    source, target = (
        ("child_functionality_id", "parent_functionality_id")
        if direction == "ancestors"
        else ("parent_functionality_id", "child_functionality_id")
    )
    rows = session.execute(
        text(f"""
            WITH RECURSIVE walk (id) AS (
                SELECT {target} FROM functionality_edge WHERE {source} = :id
                UNION
                SELECT fe.{target} FROM functionality_edge fe JOIN walk w ON fe.{source} = w.id
            )
            SELECT f.id, f.code, f.name, f.anchor_ci_id
            FROM walk w JOIN functionality f ON f.id = w.id
            ORDER BY f.code
        """),
        {"id": functionality_id},
    ).mappings()
    return [dict(r) for r in rows]


def ancestors(session: Session, functionality_id: int) -> list[dict]:
    require_row(session, "functionality", functionality_id)
    return _walk(session, functionality_id, "ancestors")


def descendants(session: Session, functionality_id: int) -> list[dict]:
    require_row(session, "functionality", functionality_id)
    return _walk(session, functionality_id, "descendants")


def link_edge(session: Session, parent_id: int, child_id: int) -> dict:
    session.execute(text("SELECT id FROM dag_lock WHERE id = 1 FOR UPDATE"))
    require_row(session, "functionality", parent_id)
    require_row(session, "functionality", child_id)
    if parent_id == child_id or any(f["id"] == parent_id for f in _walk(session, child_id, "descendants")):
        raise DagCycleDetectedError(f"Edge {parent_id} -> {child_id} would create a cycle")
    insert(
        session,
        "INSERT INTO functionality_edge (parent_functionality_id, child_functionality_id) VALUES (:p, :c)",
        p=parent_id, c=child_id,
    )
    edge = {"parent_functionality_id": parent_id, "child_functionality_id": child_id}
    record(session, "link_child", "functionality", parent_id, after=edge)
    return edge
