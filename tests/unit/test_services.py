"""Service logic with the database session replaced by a mock."""
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from app.domain.exceptions import CiTypeMismatchError, ConcurrencyDeadlockError, DagCycleDetectedError
from app.schemas import CreateRelRequest, FunctionalityEdgeInput
from app.services import rel_service
from app.services.dag_service import add_functionality_edge


def mysql_error(errno):
    return OperationalError("stmt", {}, Exception(errno, "boom"))


@pytest.fixture
def supersede_tx(monkeypatch):
    tx = MagicMock()
    monkeypatch.setattr(rel_service, "_supersede_rel_tx", tx)
    monkeypatch.setattr(rel_service.time, "sleep", lambda _: None)
    return tx


@pytest.fixture
def session_factory():
    # MagicMock context managers return a truthy __exit__, which would swallow exceptions.
    factory = MagicMock()
    session = factory.return_value.__enter__.return_value
    factory.return_value.__exit__.return_value = False
    session.begin.return_value.__exit__.return_value = False
    return factory


@pytest.mark.parametrize("errno", [1205, 1213])
def test_supersede_retries_lock_errors(supersede_tx, session_factory, errno):
    supersede_tx.side_effect = [mysql_error(errno), {"new_guid": "x"}]
    assert rel_service.supersede_rel_with_retry(session_factory, "old", None) == {"new_guid": "x"}
    assert supersede_tx.call_count == 2


def test_supersede_gives_up_after_max_attempts(supersede_tx, session_factory):
    supersede_tx.side_effect = mysql_error(1213)
    with pytest.raises(ConcurrencyDeadlockError):
        rel_service.supersede_rel_with_retry(session_factory, "old", None, max_attempts=3)
    assert supersede_tx.call_count == 3


def test_supersede_does_not_retry_other_errors(supersede_tx, session_factory):
    supersede_tx.side_effect = mysql_error(2003)
    with pytest.raises(OperationalError):
        rel_service.supersede_rel_with_retry(session_factory, "old", None)
    assert supersede_tx.call_count == 1


@pytest.mark.parametrize("row", [None, {"ci_type": 1, "allowed_type": 2}])
def test_create_rel_writes_nothing_when_ci_type_mismatches(row):
    session = MagicMock()
    session.execute.return_value.mappings.return_value.first.return_value = row
    payload = CreateRelRequest(
        guid=uuid4(),
        rel_type_id=1,
        from_date="2026-01-01T00:00:00",
        roles=[{"role_slot": s, "rel_role_type_id": s, "ci_id": s} for s in (1, 2)],
    )
    with pytest.raises(CiTypeMismatchError):
        rel_service.create_rel_atomic(session, payload)
    assert not any("INSERT" in str(call.args[0]) for call in session.execute.call_args_list)


def test_edge_that_closes_a_cycle_is_not_inserted():
    session = MagicMock()
    session.execute.return_value.first.return_value = (1,)
    with pytest.raises(DagCycleDetectedError):
        add_functionality_edge(session, FunctionalityEdgeInput(parent_functionality_id=1, child_functionality_id=2))
    assert session.execute.call_count == 1
