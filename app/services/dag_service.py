from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import DagCycleDetectedError
from app.schemas import FunctionalityEdgeInput


def add_functionality_edge(session: Session, payload: FunctionalityEdgeInput) -> dict:
    reachable = session.execute(
        text("""
            WITH RECURSIVE descendants AS (
                SELECT child_functionality_id AS id
                FROM functionality_edge
                WHERE parent_functionality_id = :child_id
                UNION
                SELECT fe.child_functionality_id
                FROM functionality_edge fe
                JOIN descendants d ON fe.parent_functionality_id = d.id
            )
            SELECT 1 FROM descendants WHERE id = :parent_id LIMIT 1
        """),
        {
            "parent_id": payload.parent_functionality_id,
            "child_id": payload.child_functionality_id,
        },
    ).first()

    if reachable:
        raise DagCycleDetectedError("Cycle detected in functionality DAG")

    session.execute(
        text("""
            INSERT INTO functionality_edge (parent_functionality_id, child_functionality_id)
            VALUES (:parent_id, :child_id)
        """),
        {
            "parent_id": payload.parent_functionality_id,
            "child_id": payload.child_functionality_id,
        },
    )
    return {
        "parent_functionality_id": payload.parent_functionality_id,
        "child_functionality_id": payload.child_functionality_id,
    }
