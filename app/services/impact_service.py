"""Impact of changing a CI: derived on every call, never stored."""
from datetime import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.schemas import to_utc_naive, utc_now
from app.services import ci_service, offering_service
from app.services.common import require_row
from app.services.functionality_service import ANCHORS_AT, EDGE_AT

# From each CI to its peers, where the type of relation lets a change through.
_NEXT = text("""
    SELECT this.ci_id, peer.ci_id
    FROM rel_role this
    JOIN rel r ON r.id = this.rel_id
    JOIN rel_type t ON t.id = r.rel_type_id
    JOIN rel_role peer ON peer.rel_id = r.id AND peer.role_slot <> this.role_slot
    WHERE this.ci_id IN :ids
      AND r.from_date <= :as_of AND (r.thru_date IS NULL OR r.thru_date >= :as_of)
      AND t.impact_direction IN ('BOTH', CONCAT('TO_SLOT_', peer.role_slot))
    ORDER BY this.ci_id, peer.ci_id
""").bindparams(bindparam("ids", expanding=True))

_FUNCTIONALITIES = text(f"""
    WITH RECURSIVE anchors AS (SELECT * FROM {ANCHORS_AT} a),
    func_dag (functionality_id) AS (
      SELECT functionality_id FROM anchors WHERE ci_id IN :ids
      UNION
      SELECT e.parent_functionality_id
      FROM func_dag d
      JOIN functionality_edge e ON e.child_functionality_id = d.functionality_id
      WHERE {EDGE_AT}
    )
    SELECT f.id AS functionality_id, f.code AS functionality_code, f.name AS functionality_name,
           a.ci_id AS anchor_ci_id
    FROM func_dag d
    JOIN functionality f ON f.id = d.functionality_id
    LEFT JOIN anchors a ON a.functionality_id = f.id
    ORDER BY f.code
""").bindparams(bindparam("ids", expanding=True))


def _walk(session: Session, root: int, as_of: datetime | None, max_depth: int) -> dict[int, int | None]:
    """Each CI a change reaches and the one it came from, by the shortest way.

    Retired CIs neither appear nor pass it on, except the one asked about.
    """
    came_from: dict[int, int | None] = {root: None}
    retired: set[int] = set()
    frontier = [root]
    for _ in range(max_depth):
        reached: dict[int, int] = {}
        for this, peer in session.execute(_NEXT, {"ids": frontier, "as_of": as_of or utc_now()}):
            if peer not in came_from and peer not in retired:
                reached.setdefault(peer, this)
        if not reached:
            break
        stages = ci_service.stages(session, list(reached), as_of)
        retired |= {ci_id for ci_id in reached if stages[ci_id] == "RETIRED"}
        frontier = [ci_id for ci_id in reached if ci_id not in retired]
        if not frontier:
            break
        came_from |= {ci_id: reached[ci_id] for ci_id in frontier}
    return came_from


def _services(session: Session, came_from: dict[int, int | None]) -> list[dict]:
    """The services among the impacted CIs, with the way from the changed CI and what users see of them."""
    cis = {
        row["id"]: row
        for row in session.execute(
            text(
                "SELECT c.id, c.external_key, c.name, t.code AS ci_type, t.is_service FROM ci c"
                " JOIN ci_type t ON t.id = c.ci_type_id WHERE c.id IN :ids"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": list(came_from)},
        ).mappings()
    }
    services = sorted(ci_id for ci_id in came_from if cis[ci_id]["is_service"])
    offerings = offering_service.published(session, services)
    found = []
    for ci_id in services:
        path, step = [], ci_id
        while step is not None:
            path.append({"ci_id": step, "name": cis[step]["name"]})
            step = came_from[step]
        fields = {name: cis[ci_id][name] for name in ("external_key", "name", "ci_type")}
        found.append({"ci_id": ci_id} | fields | {"path": path[::-1], "offerings": offerings[ci_id]})
    return found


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
) -> dict:
    require_row(session, "ci", ci_id)
    as_of = to_utc_naive(as_of) if as_of else None
    came_from = _walk(session, ci_id, as_of, max_depth)
    functionalities = session.execute(
        _FUNCTIONALITIES, {"ids": list(came_from), "at": as_of or utc_now()}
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
    return {
        "root_ci_id": ci_id,
        "impacted_ci_ids": sorted(came_from),
        "services": _services(session, came_from),
        "impacts": impacts,
    }
