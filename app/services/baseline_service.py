"""Snapshots of a set of CIs and their relations, and what changed since."""
import json

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import NotFoundError, TooLargeError
from app.schemas import BaselineInput, CiCriteria, utc_now
from app.services import ci_service
from app.services.audit_service import record
from app.services.common import insert, require_row

MAX_CIS = 10_000
_IDS = bindparam("ids", expanding=True)


def _scope_ids(session: Session, scope: dict) -> set[int]:
    if "ci_ids" in scope:
        return set(scope["ci_ids"])
    found = set(ci_service.matching(session, CiCriteria(**scope["filters"]), MAX_CIS + 1))
    if len(found) > MAX_CIS:
        raise TooLargeError(f"There are more than {MAX_CIS} CIs in the scope: narrow it down")
    return found


def _states(session: Session, ci_ids: set[int]) -> dict[str, dict[str, dict]]:
    """How the CIs are now, with who answers for them, and the relations now valid between them."""
    ids, now = {"ids": sorted(ci_ids) or [0]}, utc_now()
    columns = ", ".join(ci_service.FIELDS)
    rows = session.execute(text(f"SELECT {columns} FROM ci WHERE id IN :ids").bindparams(_IDS), ids)
    cis = {str(row["id"]): dict(row) | {"responsibles": {}} for row in rows.mappings()}
    for ci_id, role, party_id in session.execute(
        text("SELECT ci_id, role, party_id FROM ci_responsibility WHERE thru_date IS NULL AND ci_id IN :ids"
             " ORDER BY role").bindparams(_IDS), ids,
    ):
        cis[str(ci_id)]["responsibles"][role] = party_id
    rels = {
        row["guid"]: {
            "rel_type_id": row["rel_type_id"], "from_date": row["from_date"].isoformat(),
            "ci_ids": [row["one"], row["two"]],
        }
        for row in session.execute(
            text("""
                SELECT r.guid, r.rel_type_id, r.from_date, one.ci_id AS one, two.ci_id AS two
                FROM rel_role one
                JOIN rel_role two ON two.rel_id = one.rel_id AND two.role_slot = 2
                JOIN rel r ON r.id = one.rel_id
                WHERE one.role_slot = 1 AND one.ci_id IN :ids AND two.ci_id IN :ids
                  AND r.from_date <= :now AND (r.thru_date IS NULL OR r.thru_date > :now)
            """).bindparams(_IDS),
            ids | {"now": now},
        ).mappings()
    }
    return {"ci": cis, "rel": rels}


def take(session: Session, payload: BaselineInput) -> dict:
    scope = payload.model_dump(mode="json", exclude={"code", "name"}, exclude_none=True)
    ci_ids = _scope_ids(session, scope)
    # Every write on a CI, its people or its relations locks it first, so this makes one consistent picture.
    known = set(session.execute(
        text("SELECT id FROM ci WHERE id IN :ids ORDER BY id FOR SHARE").bindparams(_IDS),
        {"ids": sorted(ci_ids) or [0]},
    ).scalars())
    if missing := ci_ids - known:
        raise NotFoundError(f"There are no CIs {', '.join(map(str, sorted(missing)[:10]))}")
    states = _states(session, ci_ids)
    new_id = insert(
        session,
        "INSERT INTO baseline (code, name, scope, taken_at, actor) VALUES (:code, :name, :scope, :at, :actor)",
        code=payload.code, name=payload.name, scope=json.dumps(scope), at=utc_now(),
        actor=session.info["write_context"].principal.subject,
    )
    items = [
        {"id": new_id, "type": kind, "object": object_id, "state": json.dumps(state)}
        for kind, objects in states.items() for object_id, state in objects.items()
    ]
    if items:
        session.execute(
            text(
                "INSERT INTO baseline_item (baseline_id, object_type, object_id, state_json)"
                " VALUES (:id, :type, :object, :state)"
            ),
            items,
        )
    created = _view(session, require_row(session, "baseline", new_id))
    record(session, "create", "baseline", new_id, after=created)
    return created


def _view(session: Session, row: dict) -> dict:
    counts = dict(session.execute(
        text("SELECT object_type, COUNT(*) FROM baseline_item WHERE baseline_id = :id GROUP BY object_type"),
        {"id": row["id"]},
    ).all())
    return {
        "id": row["id"], "code": row["code"], "name": row["name"], "scope": json.loads(row["scope"]),
        "taken_at": row["taken_at"].isoformat(), "actor": row["actor"],
        "cis": counts.get("ci", 0), "rels": counts.get("rel", 0),
    }


def list_baselines(session: Session) -> list[dict]:
    """Newest first."""
    rows = session.execute(text("SELECT * FROM baseline ORDER BY id DESC")).mappings().all()
    return [_view(session, dict(row)) for row in rows]


def _items(session: Session, baseline_id: int) -> dict[str, dict[str, dict]]:
    found: dict[str, dict[str, dict]] = {"ci": {}, "rel": {}}
    for kind, object_id, state in session.execute(
        text("SELECT object_type, object_id, state_json FROM baseline_item WHERE baseline_id = :id"),
        {"id": baseline_id},
    ):
        found[kind][object_id] = json.loads(state)
    return found


def get_baseline(session: Session, baseline_id: int) -> dict:
    row = require_row(session, "baseline", baseline_id)
    items = _items(session, baseline_id)
    return _view(session, row) | {
        "ci_states": list(items["ci"].values()),
        "rel_states": [{"guid": guid} | state for guid, state in items["rel"].items()],
    }


def _in_use(states: dict[str, dict[str, dict]]) -> dict[str, dict[str, dict]]:
    """Without the retired CIs, which are no longer part of a configuration, nor their relations."""
    cis = {key: state for key, state in states["ci"].items() if state["status"] != "RETIRED"}
    rels = {key: r for key, r in states["rel"].items() if all(str(ci) in cis for ci in r["ci_ids"])}
    return {"ci": cis, "rel": rels}


def compare(session: Session, baseline_id: int, against: int | None = None) -> dict:
    """What was added, removed and changed from a baseline to another, or to now.

    Now means the CIs of the baseline and those that have come into its scope since.
    """
    base = require_row(session, "baseline", baseline_id)
    before = _items(session, baseline_id)
    if against is not None:
        require_row(session, "baseline", against)
        after = _items(session, against)
    else:
        ci_ids = {int(ci_id) for ci_id in before["ci"]} | _scope_ids(session, json.loads(base["scope"]))
        after = _states(session, ci_ids)
    before, after = _in_use(before), _in_use(after)
    result = {"baseline_id": baseline_id, "against": against, "added": {}, "removed": {}, "changed": {}}
    for kind, name in (("ci", "cis"), ("rel", "rels")):
        old, new = before[kind], after[kind]
        key = "id" if kind == "ci" else "guid"
        result["added"][name] = [{key: k} | new[k] for k in new if k not in old]
        result["removed"][name] = [{key: k} | old[k] for k in old if k not in new]
        result["changed"][name] = [
            {key: new[k].get(key, k), "changes": changes}
            for k in old if k in new and (changes := ci_service.differences(old[k], new[k]))
        ]
    return result
