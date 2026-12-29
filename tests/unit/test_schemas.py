from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import CiPatch, CreateRelRequest, UserStoryInput


def test_datetimes_with_offset_are_stored_as_utc():
    request = CreateRelRequest(guid=uuid4(), rel_type_id=1, from_date="2026-01-01T00:00:00-05:00", roles=[])
    assert request.from_date.isoformat() == "2026-01-01T05:00:00"


def test_ci_patch_cannot_change_external_key():
    with pytest.raises(ValidationError):
        CiPatch(external_key="other")


def test_user_story_takes_exactly_one_functionality():
    with pytest.raises(ValidationError):
        UserStoryInput(external_key="US-1", title="t")
    with pytest.raises(ValidationError):
        UserStoryInput(external_key="US-1", title="t", functionality_id=1, functionality_ids=[1, 2])
