"""Impact of changing a CI: derived on every call, never stored."""
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.schemas import to_utc_naive, utc_now
from app.services.common import require_row

_WALK = """
            WITH RECURSIVE
            active_rel AS (
              SELECT r.id, r.rel_type_id
              FROM rel r
              WHERE r.from_date <= :as_of
                AND (r.thru_date IS NULL OR r.thru_date >= :as_of)
            ),
            ci_graph (ci_id, depth) AS (
              SELECT :root_ci_id, 0
              UNION
              SELECT rr_peer.ci_id, g.depth + 1
              FROM ci_graph g
              JOIN rel_role rr_self ON rr_self.ci_id = g.ci_id
              JOIN active_rel ar ON ar.id = rr_self.rel_id
              JOIN rel_role rr_peer ON rr_peer.rel_id = ar.id AND rr_peer.ci_id <> g.ci_id
              WHERE g.depth < :max_depth
            ),
            impacted_cis AS (
              SELECT DISTINCT ci_id FROM ci_graph
            ),
            directly_anchored_funcs AS (
              SELECT DISTINCT f.id AS functionality_id
              FROM functionality f
              JOIN impacted_cis ic ON ic.ci_id = f.anchor_ci_id
            ),
            func_dag (functionality_id, depth) AS (
              SELECT functionality_id, 0 FROM directly_anchored_funcs
              UNION
              SELECT fe.parent_functionality_id, d.depth + 1
              FROM func_dag d
              JOIN functionality_edge fe ON fe.child_functionality_id = d.functionality_id
              WHERE d.depth < :max_dag_depth
            ),
            impacted_funcs AS (
              SELECT DISTINCT functionality_id FROM func_dag
            )
"""


def _ids_by_functionality(session: Session, sql: str, functionality_ids: list[int]) -> dict[int, list[int]]:
    found: dict[int, list[int]] = {f: [] for f in functionality_ids}
    if functionality_ids:
        query = text(sql).bindparams(bindparam("ids", expanding=True))
        for functionality_id, item_id in session.execute(query, {"ids": functionality_ids}):
            found[functionality_id].append(item_id)
    return found


def analyze_ci_impact(
    session: Session,
    ci_id: int,
    as_of: datetime | None = None,
    max_depth: int = 5,
    max_dag_depth: int = 50,
) -> dict:
    require_row(session, "ci", ci_id)
    params = {
        "root_ci_id": ci_id,
        "as_of": to_utc_naive(as_of) if as_of else utc_now(),
        "max_depth": max_depth,
        "max_dag_depth": max_dag_depth,
    }
    ci_ids = session.execute(text(_WALK + "SELECT ci_id FROM impacted_cis ORDER BY ci_id"), params).scalars().all()
    functionalities = session.execute(
        text(
            _WALK + "SELECT f.id AS functionality_id, f.code AS functionality_code, f.name AS functionality_name,"
            " f.anchor_ci_id FROM impacted_funcs i JOIN functionality f ON f.id = i.functionality_id ORDER BY f.code"
        ),
        params,
    ).mappings().all()

    ids = [f["functionality_id"] for f in functionalities]
    stories = _ids_by_functionality(
        session, "SELECT functionality_id, id FROM user_story WHERE functionality_id IN :ids ORDER BY id", ids
    )
    criteria = _ids_by_functionality(
        session,
        "SELECT us.functionality_id, ac.id FROM acceptance_criteria ac"
        " JOIN user_story us ON us.id = ac.user_story_id WHERE us.functionality_id IN :ids ORDER BY ac.id",
        ids,
    )
    cases = _ids_by_functionality(
        session, "SELECT functionality_id, id FROM test_case WHERE functionality_id IN :ids ORDER BY id", ids
    )
    impacts = [
        dict(f)
        | {
            "user_story_ids": stories[f["functionality_id"]],
            "acceptance_criteria_ids": criteria[f["functionality_id"]],
            "test_case_ids": cases[f["functionality_id"]],
            "user_stories_count": len(stories[f["functionality_id"]]),
            "acceptance_criteria_count": len(criteria[f["functionality_id"]]),
            "test_cases_count": len(cases[f["functionality_id"]]),
        }
        for f in functionalities
    ]
    return {"root_ci_id": ci_id, "impacted_ci_ids": list(ci_ids), "impacts": impacts}
