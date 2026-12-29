from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import RegisterTestCaseRequest


def register_test_case(session: Session, payload: RegisterTestCaseRequest) -> dict:
    session.execute(
        text("""
            INSERT INTO test_case (functionality_id, code, title, steps_ref)
            VALUES (:func_id, :code, :title, :steps_ref)
        """),
        {
            "func_id": payload.functionality_id,
            "code": payload.code,
            "title": payload.title,
            "steps_ref": payload.steps_ref,
        },
    )
    tc_id = session.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()
    for ac_id in payload.ac_ids:
        session.execute(
            text("""
                INSERT IGNORE INTO test_case_ac_trace (test_case_id, acceptance_criteria_id)
                VALUES (:tc_id, :ac_id)
            """),
            {"tc_id": tc_id, "ac_id": ac_id},
        )
    return {"id": tc_id, "functionality_id": payload.functionality_id}
