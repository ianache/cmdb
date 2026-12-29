import pytest

from app.api.v1.rels import _map_domain_error, _payload_hash
from app.domain.exceptions import (
    CiTypeMismatchError,
    ConcurrencyDeadlockError,
    RelNotFoundError,
    TemporalOverlapError,
)


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (RelNotFoundError(), 404, "DOMAIN_NOT_FOUND"),
        (CiTypeMismatchError(), 409, "DOMAIN_CI_TYPE_MISMATCH"),
        (TemporalOverlapError(), 409, "DOMAIN_TEMPORAL_OVERLAP"),
        (ConcurrencyDeadlockError(), 503, "CONCURRENCY_DEADLOCK"),
    ],
)
def test_domain_errors_map_to_prd_codes(exc, status, code):
    http = _map_domain_error(exc)
    assert (http.status_code, http.detail["code"]) == (status, code)


def test_payload_hash_ignores_key_order_but_not_values():
    assert _payload_hash({"a": 1, "b": 2}) == _payload_hash({"b": 2, "a": 1})
    assert _payload_hash({"a": 1}) != _payload_hash({"a": 2})
