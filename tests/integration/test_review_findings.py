"""Regressions for the problems found in code review."""
from uuid import uuid4

import pytest
from fastmcp.exceptions import ToolError

from .conftest import error_code, rel_payload
from .test_mcp_tools import call
from .test_observability import logs  # noqa: F401  (fixture)


@pytest.mark.parametrize("key", ["x" * 210, "short"])
def test_mcp_idempotency_key_length_is_enforced(api, catalog, key):
    with pytest.raises(ToolError):
        call("tool_create_rel_atomic", {"payload": rel_payload(catalog), "idempotency_key": key})
    assert api.get("/rels", rel_type_id=catalog["rel_type"]).json() == []


def test_mcp_rel_writes_require_a_key(catalog):
    with pytest.raises(ToolError):
        call("tool_create_rel_atomic", {"payload": rel_payload(catalog)})


def test_idempotency_keys_are_case_sensitive(api, catalog):
    key = f"CaseKey-{uuid4().hex}"
    assert api.post("/rels", rel_payload(catalog), key).status_code == 201
    other = api.post("/rels", rel_payload(catalog), key.upper())
    assert (other.status_code, error_code(other)) == (409, "DOMAIN_TEMPORAL_OVERLAP")


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"])
def test_out_of_range_datetimes_are_422(api, catalog, value):
    assert api.get("/rels", as_of=value).status_code == 422
    assert api.post("/rels", rel_payload(catalog, from_date=value)).status_code == 422


def test_overlong_descriptions_are_422(api, catalog, tag):
    body = {"code": f"L-{tag}", "name": "n", "description": "x" * 70000, "anchor_ci_id": catalog["cis"][0]}
    assert api.post("/functionalities", body).status_code == 422


def test_misspelled_fields_are_rejected(api, catalog, tag):
    assert api.post("/rels", rel_payload(catalog, thru_dat="2026-02-01T00:00:00")).status_code == 422
    case = {"code": f"TC-{tag}", "title": "t", "functionality_id": catalog["functionality"], "ac_id": [1]}
    assert api.post("/test-cases", case).status_code == 422
    assert api.get("/rels", rel_type_id=catalog["rel_type"]).json() == []


def test_rel_type_without_roles_is_an_arity_violation(api, tag):
    response = api.post("/rel-types", {"code": f"N-{tag}", "name": "n", "description": "n"})
    assert (response.status_code, error_code(response)) == (422, "DOMAIN_ARITY_VIOLATION")


def test_invalid_input_is_422_and_logged(api, logs):  # noqa: F811
    response = api.client.post(
        "/api/v1/ci-types", content=b'{"code": "\\ud800x", "name": 5}', headers={"content-type": "application/json"}
    )
    assert response.status_code == 422
    assert logs[-1]["error_code"] == "INVALID_ARGUMENT"


@pytest.mark.parametrize("arguments", [{"ci_id": "abc"}, {}])
def test_rejected_mcp_arguments_are_logged(logs, arguments):  # noqa: F811
    with pytest.raises(ToolError):
        call("tool_analyze_change_impact", arguments)
    entry = logs[-1]
    assert (entry["tool"], entry["error_code"]) == ("tool_analyze_change_impact", "INVALID_ARGUMENT")


def test_impact_reaches_the_top_of_a_long_chain(api, catalog):
    previous = catalog["functionality"]  # the bottom; every new node is its ancestor
    for i in range(60):
        parent = api.create(
            "/functionalities",
            {"code": f"C{i}-{catalog['tag']}", "name": "c", "anchor_ci_id": catalog["cis"][1]},
        )["id"]
        api.create(f"/functionalities/{parent}/edges", {"child_functionality_id": previous})
        previous = parent
    impacts = api.get(f"/impact/cis/{catalog['cis'][0]}").json()["impacts"]
    assert len(impacts) == 61
