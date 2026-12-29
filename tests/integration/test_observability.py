import json
import logging

import pytest

from .test_mcp_tools import call


@pytest.fixture
def logs():
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(json.loads(record.getMessage()))

    handler = Collect()
    logger = logging.getLogger("cmdb")
    logger.addHandler(handler)
    yield records
    logger.removeHandler(handler)


def test_response_carries_request_id_and_log_has_fields(api, logs):
    response = api.client.get("/api/v1/cis/999999999", headers={"X-Request-ID": "abc-123"})
    assert response.headers["X-Request-ID"] == "abc-123"
    entry = logs[-1]
    assert (entry["request_id"], entry["endpoint"], entry["error_code"]) == (
        "abc-123", "GET /api/v1/cis/{ci_id}", "DOMAIN_NOT_FOUND")
    assert entry["duration_ms"] >= 0

    generated = api.get("/ci-types")
    assert generated.headers["X-Request-ID"] == logs[-1]["request_id"]
    assert logs[-1]["error_code"] is None


def test_mcp_calls_are_logged(logs):
    with pytest.raises(Exception, match="DOMAIN_NOT_FOUND"):
        call("tool_analyze_change_impact", {"ci_id": 999999999})
    entry = logs[-1]
    assert (entry["tool"], entry["error_code"]) == ("tool_analyze_change_impact", "DOMAIN_NOT_FOUND")
    assert entry["request_id"] and entry["duration_ms"] >= 0
