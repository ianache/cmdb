from sqlalchemy.orm import Session

from app.schemas import FunctionalityInput
from app.services.common import insert, require_row


def create_functionality(session: Session, payload: FunctionalityInput) -> dict:
    require_row(session, "ci", payload.anchor_ci_id)
    new_id = insert(
        session,
        "INSERT INTO functionality (code, name, description, anchor_ci_id)"
        " VALUES (:code, :name, :description, :anchor_ci_id)",
        **payload.model_dump(),
    )
    return {"id": new_id} | payload.model_dump()
