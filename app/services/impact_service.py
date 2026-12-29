from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.orm import Session


def analyze_ci_impact(
    session: Session,
    ci_id: int,
    as_of: str | datetime | None = None,
    max_depth: int = 5,
    max_dag_depth: int = 10,
) -> dict:
    if as_of is None:
        as_of_dt = datetime.now(timezone.utc).replace(tzinfo=None)
    elif isinstance(as_of, str):
        as_of_dt = datetime.fromisoformat(as_of).replace(tzinfo=None)
    else:
        as_of_dt = as_of.replace(tzinfo=None)

    rows = session.execute(
        text("""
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
            SELECT
              f.id AS functionality_id,
              f.code AS functionality_code,
              f.name AS functionality_name,
              f.anchor_ci_id,
              COUNT(DISTINCT us.id) AS user_stories_count,
              COUNT(DISTINCT ac.id) AS acceptance_criteria_count,
              COUNT(DISTINCT tc.id) AS test_cases_count
            FROM impacted_funcs ifu
            JOIN functionality f ON f.id = ifu.functionality_id
            LEFT JOIN user_story us ON us.functionality_id = f.id
            LEFT JOIN acceptance_criteria ac ON ac.user_story_id = us.id
            LEFT JOIN test_case tc ON tc.functionality_id = f.id
            GROUP BY f.id, f.code, f.name, f.anchor_ci_id
            ORDER BY f.code
        """),
        {
            "root_ci_id": ci_id,
            "as_of": as_of_dt,
            "max_depth": max_depth,
            "max_dag_depth": max_dag_depth,
        },
    ).mappings().all()

    return {"root_ci_id": ci_id, "impacts": [dict(r) for r in rows]}
