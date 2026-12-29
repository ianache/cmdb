from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import CreateRelRequest, FunctionalityEdgeInput


def rel(slots=(1, 2), **overrides):
    return {
        "guid": str(uuid4()),
        "rel_type_id": 1,
        "from_date": "2026-01-01T00:00:00",
        "roles": [{"role_slot": s, "rel_role_type_id": s, "ci_id": s} for s in slots],
    } | overrides


def test_rel_accepts_open_ended_and_single_instant_validity():
    assert CreateRelRequest(**rel()).thru_date is None
    CreateRelRequest(**rel(thru_date="2026-01-01T00:00:00"))


def test_rel_rejects_thru_date_before_from_date():
    with pytest.raises(ValidationError, match="from_date must be <= thru_date"):
        CreateRelRequest(**rel(thru_date="2025-12-31T00:00:00"))


@pytest.mark.parametrize("slots", [(1,), (1, 1), (2, 2), (1, 3), (1, 2, 1)])
def test_rel_requires_exactly_slots_1_and_2(slots):
    with pytest.raises(ValidationError):
        CreateRelRequest(**rel(slots=slots))


def test_functionality_edge_rejects_self_loop():
    with pytest.raises(ValidationError, match="must differ"):
        FunctionalityEdgeInput(parent_functionality_id=7, child_functionality_id=7)
