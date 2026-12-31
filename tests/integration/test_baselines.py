"""US-40: snapshots and what changed since."""
import asyncio

import pytest
from fastmcp import Client
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app import mcp_server
from app.config import required
from app.domain.context import Principal

from .conftest import refused


@pytest.fixture
def world(api, ci, tag):
    """Three CIs a -> b, and a relation type to join more."""
    rel_type = api.create("/rel-types", {
        "code": f"R-{tag}", "name": "r", "description": "r",
        "roles": [
            {"role_slot": s, "allowed_ci_type_ids": [ci.type_id], "name": "r", "description": "r"} for s in (1, 2)
        ],
    })

    def join(number, one, two):
        guid = f"{number:08d}-0000-4000-8000-{tag}"
        api.create("/rels", {
            "guid": guid, "rel_type_id": rel_type["id"], "from_date": "2026-01-01T00:00:00",
            "roles": [
                {"role_slot": r["role_slot"], "rel_role_type_id": r["id"], "ci_id": c}
                for r, c in zip(rel_type["roles"], (one, two))
            ],
        })
        return guid

    cis = {name: ci(name) for name in "abc"}
    return {"cis": cis, "join": join, "rel": join(1, cis["a"], cis["b"])}


def compare(api, baseline, **params):
    response = api.get(f"/baselines/{baseline}/comparison", **params)
    assert response.status_code == 200, response.text
    return response.json()


def test_additions_removals_and_changes(api, ci, world, tag):
    a, b, c = world["cis"].values()
    first = api.create("/baselines", {"code": f"B1-{tag}", "name": "one", "filters": {"q": tag}})
    assert (first["cis"], first["rels"], first["actor"]) == (3, 1, "test-admin")
    nothing = compare(api, first["id"])
    assert all(nothing[kind] == {"cis": [], "rels": []} for kind in ("added", "removed", "changed"))

    d = ci("d")
    api.patch(f"/cis/{a}", {"name": "renamed"})
    api.create(f"/cis/{a}/responsibles", {"role": "OWNER", "party_id": ci.team})
    api.patch(f"/cis/{b}", {"status": "RETIRED"})
    api.post(f"/rels/{world['rel']}/close", {"thru_date": "2026-06-01T00:00:00"})
    new_rel = world["join"](2, c, d)

    second = api.create("/baselines", {"code": f"B2-{tag}", "name": "two", "filters": {"q": tag}})
    for found in (compare(api, first["id"]), compare(api, first["id"], against=second["id"])):
        assert [x["id"] for x in found["added"]["cis"]] == [d]
        assert [x["guid"] for x in found["added"]["rels"]] == [new_rel]
        assert [x["id"] for x in found["removed"]["cis"]] == [b]
        assert [x["guid"] for x in found["removed"]["rels"]] == [world["rel"]]
        assert found["changed"] == {"rels": [], "cis": [{"id": a, "changes": {
            "name": {"from": "a", "to": "renamed"}, "responsibles": {"from": {}, "to": {"OWNER": ci.team}},
        }}]}

    mcp_server.identity = Principal("mcp:test", "test", frozenset({"cmdb-reader"}))

    async def by_mcp():
        async with Client(mcp_server.mcp) as client:
            return (await client.call_tool("tool_compare_baseline", {"baseline_id": first["id"]})).data

    assert asyncio.run(by_mcp()) == compare(api, first["id"])


def test_a_ci_that_leaves_the_filter_shows_what_changed(api, ci, tag):
    ci_id = ci("a", environment="PRODUCTION")
    filters = {"q": tag, "environment": "PRODUCTION"}
    taken = api.create("/baselines", {"code": f"B-{tag}", "name": "b", "filters": filters})
    api.patch(f"/cis/{ci_id}", {"environment": "STAGING"})
    assert compare(api, taken["id"])["changed"]["cis"] == [
        {"id": ci_id, "changes": {"environment": {"from": "PRODUCTION", "to": "STAGING"}}}
    ]


def test_by_ids(api, world, tag):
    a, b, _ = world["cis"].values()
    payload = {"code": f"B-{tag}", "name": "b", "ci_ids": [a, b]}
    taken = api.create("/baselines", payload)
    whole = api.get(f"/baselines/{taken['id']}").json()
    assert [c["id"] for c in whole["ci_states"]] == [a, b]
    assert [r["guid"] for r in whole["rel_states"]] == [world["rel"]]
    assert taken in api.get("/baselines").json()
    assert refused(api.post("/baselines", payload)) == (409, "DOMAIN_DUPLICATE_KEY")
    assert refused(api.post("/baselines", payload | {"code": "x", "ci_ids": [999999999]})) == (404, "DOMAIN_NOT_FOUND")
    assert api.post("/baselines", payload | {"filters": {}}).status_code == 422
    assert api.get(f"/baselines/{taken['id']}/comparison", against=999999999).status_code == 404


@pytest.mark.parametrize("table", ["baseline", "baseline_item", "ci_verification"])
def test_the_application_cannot_change_them(table):
    engine = create_engine(required("DATABASE_URL"))
    with engine.connect() as connection:
        for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET {'code' if table == 'baseline' else 'note'} = 'x'"):
            with pytest.raises(OperationalError):
                connection.execute(text(sql))
    engine.dispose()


def test_a_scope_that_grew_too_much_says_so(api, ci, tag, monkeypatch):
    ci("a")
    taken = api.create("/baselines", {"code": f"B-{tag}", "name": "b", "filters": {"q": tag}})
    ci("b")
    monkeypatch.setattr("app.services.baseline_service.MAX_CIS", 1)
    assert refused(api.get(f"/baselines/{taken['id']}/comparison")) == (422, "DOMAIN_TOO_LARGE")
