import asyncio
from uuid import uuid4

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from app import mcp_server
from app.domain.context import Principal
from app.mcp_server import mcp

from .conftest import rel_payload, supersede_payload


def call(name, args, role="cmdb-editor"):
    mcp_server.identity = Principal("mcp:test", "test", frozenset({role}))

    async def run():
        async with Client(mcp) as client:
            return (await client.call_tool(name, args)).data

    return asyncio.run(run())


def test_impact_matches_rest(api, catalog):
    api.create("/rels", rel_payload(catalog))
    args = {"ci_id": catalog["cis"][1], "as_of": "2026-02-01T00:00:00"}
    rest = api.get(f"/impact/cis/{args['ci_id']}", as_of=args["as_of"]).json()
    assert call("tool_analyze_change_impact", args) == rest
    assert rest["impacts"], "the comparison must not be between two empty results"


def test_domain_errors_carry_their_code(api, catalog):
    with pytest.raises(ToolError, match="DOMAIN_NOT_FOUND"):
        call("tool_analyze_change_impact", {"ci_id": 999999999})
    with pytest.raises(ToolError, match="DOMAIN_DAG_CYCLE_DETECTED"):
        f = catalog["functionality"]
        call("tool_link_functionality_edge", {"parent_id": f, "child_id": f})


def test_rel_is_created_and_superseded_once(api, catalog):
    payload = rel_payload(catalog)
    created = call("tool_create_rel_atomic", {"payload": payload, "idempotency_key": uuid4().hex})
    args = {"rel_guid": created["guid"], "payload": supersede_payload(catalog), "idempotency_key": uuid4().hex}
    first = call("tool_supersede_rel", args)
    assert call("tool_supersede_rel", args) == first
    active = api.get("/rels", rel_type_id=catalog["rel_type"], as_of="2026-07-01T00:00:00").json()
    assert [r["guid"] for r in active] == [first["new_guid"]]


def test_functionality_story_and_test_case_tools(api, catalog):
    child = api.create(
        "/functionalities", {"code": f"C-{catalog['tag']}", "name": "c", "anchor_ci_id": catalog["cis"][0]}
    )["id"]
    call("tool_link_functionality_edge", {"parent_id": catalog["functionality"], "child_id": child})
    story = call("tool_create_user_story", {"payload": {
        "external_key": f"US-{catalog['tag']}", "title": "s", "functionality_id": child,
        "acceptance_criteria": [{"code": "1", "description": "a"}]}})
    case = call("tool_register_test_case", {"payload": {
        "code": f"TC-{catalog['tag']}", "title": "t", "functionality_id": child,
        "ac_ids": [story["acceptance_criteria"][0]["id"]]}})
    assert api.get(f"/functionalities/{child}/test-cases").json()[0]["id"] == case["id"]


def test_writes_are_audited_under_the_server_identity(api, catalog, logs):
    payload = rel_payload(catalog)
    call("tool_create_rel_atomic", {"payload": payload, "idempotency_key": uuid4().hex, "reason": "Alta inicial"})
    [event] = api.get("/audit-events", object_type="rel", object_id=payload["guid"]).json()["items"]
    assert (event["actor"], event["channel"], event["reason"]) == ("mcp:test", "MCP", "Alta inicial")
    entry = next(e for e in logs if "tool" in e)
    assert (entry["actor"], entry["request_id"]) == ("mcp:test", event["request_id"])


WRITES = ["tool_create_rel_atomic", "tool_supersede_rel", "tool_link_functionality_edge",
          "tool_create_user_story", "tool_register_test_case"]


def test_a_reader_identity_cannot_write(catalog):
    f = {"functionality_id": catalog["functionality"]}
    arguments = {
        "tool_create_rel_atomic": {"payload": rel_payload(catalog), "idempotency_key": uuid4().hex},
        "tool_supersede_rel": {
            "rel_guid": str(uuid4()), "payload": supersede_payload(catalog), "idempotency_key": uuid4().hex},
        "tool_link_functionality_edge": {"parent_id": 1, "child_id": 2},
        "tool_create_user_story": {"payload": {"external_key": "x", "title": "x"} | f},
        "tool_register_test_case": {"payload": {"code": "x", "title": "x"} | f},
    }
    assert set(arguments) == set(WRITES)
    for name in WRITES:
        with pytest.raises(ToolError, match="FORBIDDEN"):
            call(name, arguments[name], role="cmdb-reader")
    assert call("tool_analyze_change_impact", {"ci_id": catalog["cis"][0]}, role="cmdb-reader")
