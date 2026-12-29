from fastapi import APIRouter

from app.api.deps import Db, Editor, OptionalKey
from app.db.tx import idempotent_write
from app.schemas import AcInput, EpicInput, RegisterTestCaseRequest, UserStoryInput
from app.services import trace_service

router = APIRouter(prefix="/api/v1", tags=["traceability"])


def _write(operation, payload, context, key, endpoint):
    return idempotent_write(
        operation, context=context, key=key, endpoint=endpoint, payload=payload.model_dump(mode="json")
    )


@router.post("/epics", status_code=201)
def create_epic(payload: EpicInput, context: Editor, key: OptionalKey = None):
    return _write(lambda s: trace_service.create_epic(s, payload), payload, context, key, "POST:/api/v1/epics")


@router.get("/epics")
def list_epics(db: Db):
    return trace_service.list_epics(db)


@router.post("/user-stories", status_code=201)
def create_user_story(payload: UserStoryInput, context: Editor, key: OptionalKey = None):
    return _write(
        lambda s: trace_service.create_user_story(s, payload), payload, context, key, "POST:/api/v1/user-stories"
    )


@router.get("/user-stories/{user_story_id}")
def get_user_story(user_story_id: int, db: Db):
    return trace_service.get_user_story(db, user_story_id)


@router.post("/user-stories/{user_story_id}/acs", status_code=201)
def add_ac(user_story_id: int, payload: AcInput, context: Editor, key: OptionalKey = None):
    return _write(
        lambda s: trace_service.add_acceptance_criteria(s, user_story_id, payload),
        payload,
        context,
        key,
        f"POST:/api/v1/user-stories/{user_story_id}/acs",
    )


@router.post("/test-cases", status_code=201)
def register_test_case(payload: RegisterTestCaseRequest, context: Editor, key: OptionalKey = None):
    return _write(
        lambda s: trace_service.register_test_case(s, payload), payload, context, key, "POST:/api/v1/test-cases"
    )
