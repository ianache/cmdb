"""Retry and error contract of the write transaction, with the database replaced by a mock."""
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api.errors import error_detail
from app.db import tx
from app.domain.exceptions import (
    ConcurrencyDeadlockError,
    DuplicateKeyError,
    TemporalOverlapError,
)


def mysql_error(errno, kind=OperationalError):
    return kind("stmt", {}, Exception(errno, "boom"))


@pytest.fixture
def factory(monkeypatch):
    monkeypatch.setattr(tx.time, "sleep", lambda _: None)
    # MagicMock context managers return a truthy __exit__, which would swallow exceptions.
    factory = MagicMock()
    session = factory.return_value.__enter__.return_value
    factory.return_value.__exit__.return_value = False
    session.begin.return_value.__exit__.return_value = False
    return factory


@pytest.mark.parametrize("errno", [1205, 1213])
def test_lock_errors_are_retried(factory, errno):
    operation = MagicMock(side_effect=[mysql_error(errno), {"ok": True}])
    assert tx.run_write(operation, factory) == {"ok": True}
    assert operation.call_count == 2


def test_gives_up_after_three_attempts(factory):
    operation = MagicMock(side_effect=mysql_error(1213))
    with pytest.raises(ConcurrencyDeadlockError):
        tx.run_write(operation, factory)
    assert operation.call_count == 3


def test_other_errors_are_not_retried(factory):
    operation = MagicMock(side_effect=mysql_error(2003))
    with pytest.raises(OperationalError):
        tx.run_write(operation, factory)
    assert operation.call_count == 1


def test_duplicate_key_becomes_domain_error(factory):
    with pytest.raises(DuplicateKeyError):
        tx.run_write(MagicMock(side_effect=mysql_error(1062, IntegrityError)), factory)


def test_payload_hash_ignores_key_order_but_not_values():
    assert tx.payload_hash({"a": 1, "b": 2}) == tx.payload_hash({"b": 2, "a": 1})
    assert tx.payload_hash({"a": 1}) != tx.payload_hash({"a": 2})


def test_retryable_flag_only_on_contention():
    assert error_detail(ConcurrencyDeadlockError("x"))["retryable"] is True
    assert "retryable" not in error_detail(TemporalOverlapError("x"))
