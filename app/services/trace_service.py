"""Agile and QA traceability: epics, user stories, acceptance criteria and test cases."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import AcInput, EpicInput, RegisterTestCaseRequest, UserStoryInput
from app.services.audit_service import record
from app.services.common import insert, require_row


def create_epic(session: Session, payload: EpicInput) -> dict:
    new_id = insert(
        session, "INSERT INTO epic (external_key, title) VALUES (:external_key, :title)", **payload.model_dump()
    )
    created = {"id": new_id} | payload.model_dump()
    record(session, "create", "epic", new_id, after=created)
    return created


def list_epics(session: Session) -> list[dict]:
    rows = session.execute(text("SELECT id, external_key, title FROM epic ORDER BY external_key"))
    return [dict(r) for r in rows.mappings()]


def _insert_ac(session: Session, user_story_id: int, ac: AcInput) -> dict:
    new_id = insert(
        session,
        "INSERT INTO acceptance_criteria (user_story_id, code, description) VALUES (:us, :code, :description)",
        us=user_story_id, **ac.model_dump(),
    )
    return {"id": new_id, "user_story_id": user_story_id} | ac.model_dump()


def create_user_story(session: Session, payload: UserStoryInput) -> dict:
    require_row(session, "functionality", payload.functionality_id)
    if payload.epic_id is not None:
        require_row(session, "epic", payload.epic_id)
    fields = payload.model_dump(exclude={"acceptance_criteria"})
    new_id = insert(
        session,
        "INSERT INTO user_story (epic_id, functionality_id, external_key, title)"
        " VALUES (:epic_id, :functionality_id, :external_key, :title)",
        **fields,
    )
    acs = [_insert_ac(session, new_id, ac) for ac in payload.acceptance_criteria]
    created = {"id": new_id} | fields | {"acceptance_criteria": acs}
    record(session, "create", "user_story", new_id, after=created)
    return created


def add_acceptance_criteria(session: Session, user_story_id: int, payload: AcInput) -> dict:
    require_row(session, "user_story", user_story_id)
    created = _insert_ac(session, user_story_id, payload)
    record(session, "add_acceptance_criteria", "user_story", user_story_id, after=created)
    return created


def get_user_story(session: Session, user_story_id: int) -> dict:
    story = require_row(session, "user_story", user_story_id)
    acs = session.execute(
        text(
            "SELECT id, user_story_id, code, description FROM acceptance_criteria"
            " WHERE user_story_id = :id ORDER BY id"
        ),
        {"id": user_story_id},
    ).mappings()
    fields = ("id", "epic_id", "functionality_id", "external_key", "title")
    return {k: story[k] for k in fields} | {"acceptance_criteria": [dict(a) for a in acs]}


def register_test_case(session: Session, payload: RegisterTestCaseRequest) -> dict:
    require_row(session, "functionality", payload.functionality_id)
    ac_ids = sorted(set(payload.ac_ids))
    for ac_id in ac_ids:
        require_row(session, "acceptance_criteria", ac_id)
    tc_id = insert(
        session,
        "INSERT INTO test_case (functionality_id, code, title, steps_ref)"
        " VALUES (:functionality_id, :code, :title, :steps_ref)",
        **payload.model_dump(exclude={"ac_ids"}),
    )
    for ac_id in ac_ids:
        insert(
            session,
            "INSERT INTO test_case_ac_trace (test_case_id, acceptance_criteria_id) VALUES (:tc, :ac)",
            tc=tc_id, ac=ac_id,
        )
    record(session, "create", "test_case", tc_id, after={"id": tc_id} | payload.model_dump() | {"ac_ids": ac_ids})
    return {"id": tc_id, "functionality_id": payload.functionality_id, "ac_ids": ac_ids}


def list_test_cases(session: Session, functionality_id: int) -> list[dict]:
    require_row(session, "functionality", functionality_id)
    cases = {
        r["id"]: dict(r) | {"ac_ids": []}
        for r in session.execute(
            text("SELECT id, code, title, steps_ref FROM test_case WHERE functionality_id = :f ORDER BY code"),
            {"f": functionality_id},
        ).mappings()
    }
    links = session.execute(
        text(
            "SELECT l.test_case_id, l.acceptance_criteria_id FROM test_case_ac_trace l"
            " JOIN test_case tc ON tc.id = l.test_case_id WHERE tc.functionality_id = :f"
            " ORDER BY l.acceptance_criteria_id"
        ),
        {"f": functionality_id},
    )
    for tc_id, ac_id in links:
        cases[tc_id]["ac_ids"].append(ac_id)
    return list(cases.values())
