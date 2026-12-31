"""US-44: how good the information is, and which CIs pull it down."""
import asyncio

import pytest
from fastmcp import Client

from app import mcp_server
from app.domain.context import Principal
from app.services import indicator_service

FULL = {"description": "d", "environment": "TEST", "criticality": "LOW", "classification": "PUBLIC"}


@pytest.fixture
def fleet(api, ci):
    """good: complete and verified; bare: neither; wrong: differs from reality; planned: does not count."""
    cis = {name: ci(name, active=True, **(FULL if name != "bare" else {})) for name in ("good", "bare", "wrong")}
    cis["planned"] = ci("planned")
    api.create(f"/cis/{cis['good']}/verifications", {"result": "MATCH"})
    api.create(f"/cis/{cis['wrong']}/verifications", {
        "result": "MISMATCH", "differences": [{"attribute": "environment", "found": "STAGING"}],
    })
    return cis


def group(api, by, key, value):
    [found] = [g for g in api.get("/indicators", group_by=by).json()["groups"] if g[key] == value]
    return {i["code"]: i for i in found["indicators"]}


def behind(api, link):
    """Every CI of the list an indicator links to."""
    found, cursor = [], None
    while True:
        page = api.client.get(link + (f"&cursor={cursor}" if cursor else "")).json()
        found += [c["id"] for c in page["items"]]
        if not (cursor := page["next_cursor"]):
            return found


def test_values_formula_and_links_by_type(api, ci, fleet):
    found = group(api, "ci_type", "ci_type", ci.type_code)
    figures = {code: (i["numerator"], i["denominator"], i["percent"]) for code, i in found.items()}
    assert figures == {"completeness": (2, 3, 66.6), "accuracy": (1, 2, 50.0), "currency": (2, 3, 66.6)}
    failing = {"completeness": [fleet["bare"]], "accuracy": [fleet["wrong"]], "currency": [fleet["bare"]]}
    for code, indicator in found.items():
        assert indicator["formula"]
        assert behind(api, indicator["failing_cis"]) == failing[code]
        assert indicator["failing"] == 1


def test_by_owner(api, ci, fleet):
    found = group(api, "owner", "owner", {"party_id": ci.team, "name": "team"})
    assert (found["completeness"]["numerator"], found["completeness"]["denominator"]) == (2, 3)
    failing = {code: behind(api, indicator["failing_cis"]) for code, indicator in found.items()}
    assert failing == {"completeness": [fleet["bare"]], "accuracy": [fleet["wrong"]], "currency": [fleet["bare"]]}


def test_every_link_lists_exactly_what_fails(api, owner, ci, fleet, tag):
    """The tests above check the ids; this one, the counts of every group, also of the CIs nobody owns."""
    owner.exec_driver_sql("INSERT INTO ci (ci_type_id, external_key, name, status) VALUES (%s, %s, 'x', 'ACTIVE')",
                          (ci.type_id, f"orphan-{tag}"))
    for by in ("ci_type", "owner"):
        answer = api.get("/indicators", group_by=by).json()
        for part in [answer, *answer["groups"]]:
            for indicator in part["indicators"]:
                assert len(behind(api, indicator["failing_cis"])) == indicator["failing"], indicator
        for i, total in enumerate(answer["indicators"]):
            assert total["denominator"] == sum(g["indicators"][i]["denominator"] for g in answer["groups"])
    assert group(api, "owner", "owner", None)["completeness"]["failing"] >= 1


def test_a_type_code_with_symbols_still_links(api, tag):
    code = f"AMP-{tag} +#&B"
    type_id = api.create("/ci-types", {"code": code, "name": "t"})["id"]
    team = api.create("/parties", {"kind": "TEAM", "external_key": f"o-{tag}", "name": "o"})["id"]
    ci_id = api.create("/cis", {"ci_type_id": type_id, "external_key": f"k-{tag}", "name": "k"})["id"]
    api.create(f"/cis/{ci_id}/responsibles", {"role": "OWNER", "party_id": team})
    api.patch(f"/cis/{ci_id}", {"status": "ACTIVE"})
    found = group(api, "ci_type", "ci_type", code)
    assert behind(api, found["completeness"]["failing_cis"]) == [ci_id]
    assert (found["accuracy"]["denominator"], found["accuracy"]["percent"]) == (0, None)


def test_almost_all_is_not_all():
    assert indicator_service.percent(9999, 10000) == 99.9
    assert indicator_service.percent(3, 3) == 100
    assert indicator_service.percent(0, 0) is None


def test_a_resolved_discrepancy_no_longer_counts(api, ci, fleet):
    [case] = api.get("/discrepancies", ci_id=fleet["wrong"]).json()["items"]
    api.post(f"/discrepancies/{case['id']}/resolve", {"resolution": "KEEP", "note": "checked"})
    assert group(api, "ci_type", "ci_type", ci.type_code)["accuracy"]["percent"] == 100


def test_mcp_says_the_same(api, ci, fleet, tag):
    mcp_server.identity = Principal("mcp:test", "test", frozenset({"cmdb-reader"}))

    async def call(name, args):
        async with Client(mcp_server.mcp) as client:
            return (await client.call_tool(name, args)).data

    assert asyncio.run(call("tool_get_indicators", {"group_by": "ci_type"})) == api.get(
        "/indicators", group_by="ci_type"
    ).json()
    source = api.create("/sources", {"code": f"m-{tag}", "name": "m"})["code"]
    item = {"finding_key": "1", "ci_id": fleet["good"], "title": "t", "severity": "LOW", "status": "OPEN"}
    api.post(f"/sources/{source}/findings", {"items": [item]})
    rest = api.get("/findings", ci_id=fleet["good"]).json()
    assert rest["items"] and asyncio.run(call("tool_list_findings", {"filters": {"ci_id": fleet["good"]}})) == rest
    supplier = api.create("/parties", {"kind": "SUPPLIER", "external_key": f"p-{tag}", "name": "p"})["id"]
    api.create("/agreements", {"code": tag, "name": "a", "supplier_id": supplier, "start_date": "2026-01-01"})
    rest = api.get("/agreements", supplier_id=supplier).json()
    assert rest["items"] and asyncio.run(call("tool_list_agreements", {"filters": {"supplier_id": supplier}})) == rest


def test_unknown_group(api):
    assert api.get("/indicators", group_by="color").status_code == 422
