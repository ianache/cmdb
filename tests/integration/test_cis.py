"""MVP 2: attributes, responsibles, life cycle, search and history of CIs."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastmcp import Client
from sqlalchemy import text

from app import mcp_server
from app.domain.context import Principal
from app.schemas import utc_now

from .conftest import error_code

COMPLETE = {
    "description": "d", "environment": "PRODUCTION", "criticality": "HIGH", "classification": "INTERNAL",
}


@pytest.fixture
def make(api, tag, catalog):
    def ci(suffix, **fields):
        payload = {"ci_type_id": catalog["ci_types"][0], "external_key": f"{suffix}-{tag}", "name": suffix}
        return api.create("/cis", payload | fields)
    return ci


@pytest.fixture
def party(api, tag):
    def create(name, kind="TEAM"):
        return api.create("/parties", {"kind": kind, "external_key": f"{name}-{tag}", "name": name})["id"]
    return create


def own(api, ci, party_id, role="OWNER", **fields):
    return api.post(f"/cis/{ci}/responsibles", {"role": role, "party_id": party_id} | fields)


def refused(response):
    return response.status_code, error_code(response)


# --- US-25


def test_a_ci_says_what_is_missing(api, make, party):
    ci = make("a")
    assert ci["missing"] == ["description", "environment", "criticality", "classification", "owner"]
    assert ci["environment"] is None and ci["owner"] is None
    team = party("team")
    own(api, ci["id"], team)
    updated = api.patch(f"/cis/{ci['id']}", COMPLETE).json()
    assert updated["missing"] == [] and updated["owner"] == {"party_id": team, "name": "team"}
    kept = api.patch(f"/cis/{ci['id']}", {"environment": None, "name": "b"}).json()
    assert (kept["environment"], kept["name"]) == ("PRODUCTION", "b")


@pytest.mark.parametrize("field", ["environment", "criticality", "classification", "status"])
def test_values_are_controlled(api, make, field):
    assert api.patch(f"/cis/{make('a')['id']}", {field: "whatever"}).status_code == 422


# --- US-27


def test_only_known_transitions(api, make, party):
    ci = make("a")["id"]
    own(api, ci, party("team"))

    def go(stage):
        return api.patch(f"/cis/{ci}", {"status": stage})

    assert refused(go("MAINTENANCE")) == (409, "DOMAIN_INVALID_TRANSITION")
    for stage in ("BUILD", "ACTIVE", "MAINTENANCE", "ACTIVE", "ACTIVE", "RETIRED"):
        assert go(stage).status_code == 200, stage
    for stage in ("ACTIVE", "BUILD", "MAINTENANCE"):
        assert refused(go(stage)) == (409, "DOMAIN_INVALID_TRANSITION")
    assert go("PLANNED").json()["status"] == "PLANNED"


def test_a_ci_is_not_born_active(api, catalog, tag):
    payload = {"ci_type_id": catalog["ci_types"][0], "external_key": tag, "name": "a", "status": "ACTIVE"}
    assert api.post("/cis", payload).status_code == 422


# --- US-26


def test_active_needs_an_owner_and_keeps_it(api, make, party):
    ci, ana, luis = make("a")["id"], party("ana", "PERSON"), party("luis", "PERSON")
    assert refused(api.patch(f"/cis/{ci}", {"status": "ACTIVE"})) == (409, "DOMAIN_OWNER_REQUIRED")
    own(api, ci, ana, "SUPPORT")
    assert refused(api.patch(f"/cis/{ci}", {"status": "ACTIVE"})) == (409, "DOMAIN_OWNER_REQUIRED")
    assert own(api, ci, ana).status_code == 201
    assert api.patch(f"/cis/{ci}", {"status": "ACTIVE"}).status_code == 200
    assert refused(api.post(f"/cis/{ci}/responsibles/OWNER/close", {})) == (409, "DOMAIN_OWNER_REQUIRED")
    assert api.post(f"/cis/{ci}/responsibles/SUPPORT/close", {}).status_code == 200
    assert refused(api.post(f"/cis/{ci}/responsibles/SUPPORT/close", {})) == (404, "DOMAIN_NOT_FOUND")
    assert own(api, ci, luis).status_code == 201
    assert api.get(f"/cis/{ci}").json()["owner"]["name"] == "luis"


def test_who_was_the_owner_on_a_date(api, make, party):
    ci, ana, luis = make("a")["id"], party("ana", "PERSON"), party("luis", "PERSON")
    own(api, ci, ana, from_date="2026-01-01T00:00:00Z")
    own(api, ci, luis, from_date="2026-03-01T00:00:00Z")

    def owner(at):
        return [r["name"] for r in api.get(f"/cis/{ci}/responsibles", as_of=at).json()]

    assert owner("2025-12-31T23:59:59Z") == []
    assert owner("2026-02-28T23:59:59Z") == ["ana"]
    assert owner("2026-03-01T00:00:00Z") == ["luis"]  # one holder at the handover
    for start in ("2026-03-01T00:00:00Z", "2026-02-01T00:00:00Z", (utc_now() + timedelta(days=1)).isoformat()):
        assert refused(own(api, ci, ana, from_date=start)) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    api.post(f"/cis/{ci}/responsibles/OWNER/close", {"thru_date": "2026-05-01T00:00:00Z"})
    assert owner("2026-06-01T00:00:00Z") == []
    assert refused(own(api, ci, ana, from_date="2026-04-01T00:00:00Z")) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    assert own(api, ci, ana, from_date="2026-05-01T00:00:00Z").status_code == 201


def test_nobody_leaves_with_cis_in_charge(api, make, party):
    ci, ana, luis = make("a")["id"], party("ana", "PERSON"), party("luis", "PERSON")
    own(api, ci, ana)
    assert refused(api.patch(f"/parties/{ana}", {"is_active": False})) == (409, "DOMAIN_PARTY_IN_USE")
    own(api, ci, luis)
    assert api.patch(f"/parties/{ana}", {"is_active": False}).json()["is_active"] is False
    assert refused(own(api, ci, ana)) == (409, "DOMAIN_PARTY_INACTIVE")
    assert ana not in [p["id"] for p in api.get("/parties").json()]
    assert ana in [p["id"] for p in api.get("/parties", include_inactive=True, kind="PERSON").json()]


def test_simultaneous_handovers_leave_one_owner(admin, api, make, party):
    ci, parties = make("a")["id"], [party(f"p{i}") for i in range(6)]
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda p: own(admin(), ci, p).status_code, parties))
    assert set(results) <= {201, 409} and 201 in results
    assert len(api.get(f"/cis/{ci}/responsibles").json()) == 1


def test_activating_while_the_owner_leaves(admin, api, make, party):
    team = party("team")
    for n in range(8):
        ci = make(f"r{n}")["id"]
        own(api, ci, team)
        with ThreadPoolExecutor(2) as pool:
            activate = pool.submit(lambda: admin().patch(f"/cis/{ci}", {"status": "ACTIVE"}))
            leave = pool.submit(lambda: admin().post(f"/cis/{ci}/responsibles/OWNER/close", {}))
        assert sorted([activate.result().status_code, leave.result().status_code]) == [200, 409]
        found = api.get(f"/cis/{ci}").json()
        assert (found["status"] == "ACTIVE") == (found["owner"] is not None)


# --- US-28


def by_mcp(**filters):
    mcp_server.identity = Principal("mcp:test", "test", frozenset({"cmdb-reader"}))

    async def run():
        async with Client(mcp_server.mcp) as client:
            return (await client.call_tool("tool_search_cis", {"filters": filters})).data

    return asyncio.run(run())


def test_rest_and_mcp_find_the_same(api, make, party, catalog, tag):
    team = party("team")
    full, half = make("full", **COMPLETE), make("half", environment="TEST")
    own(api, full["id"], team)
    own(api, half["id"], team, "SUPPORT")
    api.patch(f"/cis/{full['id']}", {"status": "ACTIVE"})
    cases = [
        ({"q": tag}, {*catalog["cis"], full["id"], half["id"]}),
        ({"q": f"FULL-{tag}"}, {full["id"]}),
        ({"ci_type": f"T1-{tag}"}, {catalog["cis"][0], full["id"], half["id"]}),
        ({"q": tag, "status": "ACTIVE"}, {full["id"]}),
        ({"q": tag, "environment": "TEST"}, {half["id"]}),
        ({"q": tag, "criticality": "HIGH", "classification": "INTERNAL"}, {full["id"]}),
        ({"party_id": team}, {full["id"], half["id"]}),
        ({"party_id": team, "responsible_role": "OWNER"}, {full["id"]}),
        ({"q": tag, "incomplete": False}, {full["id"]}),
        ({"q": tag, "incomplete": True}, {*catalog["cis"], half["id"]}),
        ({"q": f"%{tag}"}, set()),
        ({"q": f"full_{tag}"}, set()),
        ({"q": f"!{tag}"}, set()),
    ]
    for filters, expected in cases:
        found = api.get("/cis", **filters).json()
        assert {ci["id"] for ci in found["items"]} == expected, filters
        assert by_mcp(**filters) == found, filters
    assert api.get("/cis", q=f"full-{tag}").json()["items"] == [api.get(f"/cis/{full['id']}").json()]


def test_pages_neither_repeat_nor_skip(api, make, tag, catalog):
    ids = [*catalog["cis"], *(make(f"p{n}")["id"] for n in range(3))]
    seen, cursor = [], None
    while True:
        page = api.get("/cis", q=tag, limit=2, **({"cursor": cursor} if cursor else {})).json()
        seen += [ci["id"] for ci in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert seen == ids


@pytest.mark.parametrize("filters", [
    {"limit": 0}, {"limit": 201}, {"status": "x"}, {"unknown": "1"}, {"responsible_role": "OWNER"}, {"q": ""},
])
def test_bad_filters_are_422(api, filters):
    assert api.get("/cis", **filters).status_code == 422


# --- US-29


def moment(owner):
    return owner.execute(text("SELECT UTC_TIMESTAMP(6)")).scalar().isoformat()


def test_history_and_state_on_a_date(api, as_user, owner, make, party):
    before = moment(owner)
    ci, ana, luis = make("a")["id"], party("ana", "PERSON"), party("luis", "PERSON")
    created = moment(owner)
    own(api, ci, ana)
    api.patch(f"/cis/{ci}", COMPLETE | {"status": "ACTIVE"}, headers={"X-Change-Reason": "go live"})
    active = moment(owner)
    own(api, ci, luis)
    api.patch(f"/cis/{ci}", {"status": "RETIRED", "name": "z"})

    reader = as_user("r", "cmdb-reader")
    assert reader.get(f"/cis/{ci}", as_of=before).status_code == 404
    first = reader.get(f"/cis/{ci}", as_of=created).json()
    assert (first["status"], first["owner"], first["environment"]) == ("PLANNED", None, None)
    then = reader.get(f"/cis/{ci}", as_of=active).json()
    assert (then["status"], then["owner"]["name"], then["name"], then["missing"]) == ("ACTIVE", "ana", "a", [])
    assert reader.get(f"/cis/{ci}", as_of=moment(owner)).json() == reader.get(f"/cis/{ci}").json()

    events = reader.get(f"/cis/{ci}/history").json()["items"]
    assert [e["action"] for e in events] == [
        "update", "assign_responsible", "update", "assign_responsible", "create",
    ]
    assert events[0]["changes"] == {
        "status": {"from": "ACTIVE", "to": "RETIRED"}, "name": {"from": "a", "to": "z"},
    }
    handover = events[1]["changes"]["OWNER"]
    assert (handover["from"]["name"], handover["to"]["name"]) == ("ana", "luis")
    assert events[2]["reason"] == "go live"
    assert "actor" not in events[0]
    page = reader.get(f"/cis/{ci}/history", limit=2).json()
    assert reader.get(f"/cis/{ci}/history", limit=5, cursor=page["next_cursor"]).json()["items"] == events[2:]


def test_a_ci_older_than_the_audit_trail(api, owner, catalog, tag):
    """As left by the seed: a row without a creation event."""
    owner.execute(text(
        "INSERT INTO ci (ci_type_id, external_key, name, created_at) VALUES (:t, :k, 'old', '2020-01-01')"
    ), {"t": catalog["ci_types"][0], "k": tag})
    ci = owner.execute(text("SELECT id FROM ci WHERE external_key = :k"), {"k": tag}).scalar_one()
    assert api.get(f"/cis/{ci}", as_of="2019-01-01T00:00:00Z").status_code == 404
    assert refused(api.get(f"/cis/{ci}", as_of="2021-01-01T00:00:00Z")) == (409, "DOMAIN_HISTORY_UNAVAILABLE")
    untouched = moment(owner)
    assert api.get(f"/cis/{ci}", as_of=untouched).json()["name"] == "old"
    api.patch(f"/cis/{ci}", {"name": "new"})
    assert api.get(f"/cis/{ci}", as_of=untouched).json()["name"] == "old"
    assert api.get(f"/cis/{ci}").json()["name"] == "new"
