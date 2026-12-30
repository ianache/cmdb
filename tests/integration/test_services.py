"""MVP 3: roles with several CI types, services, offerings and directed impact."""
import asyncio

import pytest
from fastmcp import Client
from sqlalchemy import text

from app import mcp_server
from app.domain.context import Principal

from .conftest import error_code

SERVICE_TYPES = {"BUSINESS_SERVICE", "TECHNOLOGY_SERVICE"}


def refused(response):
    return response.status_code, error_code(response)


class World:
    """Builds CIs and relations by the codes of their types."""

    def __init__(self, api, tag):
        self.api, self.tag, self.n = api, tag, 0
        self.types = {t["code"]: t for t in api.get("/ci-types").json()}
        self.rel_types = {t["code"]: t for t in api.get("/rel-types").json()}
        party = {"kind": "TEAM", "external_key": f"team-{tag}", "name": "team"}
        self.team = api.create("/parties", party)["id"]

    def ci_type(self, code, **fields):
        code = f"{code}-{self.tag}"
        self.types[code] = self.api.create("/ci-types", {"code": code, "name": code} | fields)
        return code

    def rel_type(self, code, one, two, **fields):
        roles = [
            {"role_slot": slot, "name": "r", "description": "r",
             "allowed_ci_type_ids": [self.types[t]["id"] for t in types]}
            for slot, types in ((1, one), (2, two))
        ]
        payload = {"code": f"{code}-{self.tag}", "name": code, "description": code, "roles": roles} | fields
        self.rel_types[code] = self.api.create("/rel-types", payload)
        return self.rel_types[code]

    def ci(self, ci_type, name, active=True):
        self.n += 1
        payload = {"ci_type_id": self.types[ci_type]["id"], "external_key": f"{self.n}-{self.tag}", "name": name}
        ci = self.api.create("/cis", payload)["id"]
        if active:
            self.api.create(f"/cis/{ci}/responsibles", {"role": "OWNER", "party_id": self.team})
            assert self.api.patch(f"/cis/{ci}", {"status": "ACTIVE"}).status_code == 200
        return ci

    def rel(self, code, one, two, start="2026-01-01T00:00:00"):
        rel_type = self.rel_types[code]
        self.n += 1
        return self.api.post("/rels", {
            "guid": f"{self.n:08d}-0000-4000-8000-{self.tag}", "rel_type_id": rel_type["id"], "from_date": start,
            "roles": [
                {"role_slot": r["role_slot"], "rel_role_type_id": r["id"], "ci_id": ci}
                for r, ci in zip(rel_type["roles"], (one, two))
            ],
        })

    def offering(self, service, code="gold", **fields):
        return self.api.post("/offerings", {
            "service_ci_id": service, "code": f"{code}-{self.tag}", "name": code, "availability_target": 99.95,
            "support_hours": "24x7", "resolution_minutes": 60,
        } | fields)


@pytest.fixture
def world(api, tag):
    return World(api, tag)


def impact(api, ci, **params):
    response = api.get(f"/impact/cis/{ci}", **params)
    assert response.status_code == 200, response.text
    return response.json()


# --- US-30


def test_a_role_admits_several_types(api, world):
    server, base, other = (world.ci_type(code) for code in ("SERVER", "BASE", "OTHER"))
    created = world.rel_type("RUNS", [server], [server, base])
    assert created["roles"][1]["allowed_ci_type_ids"] == [world.types[server]["id"], world.types[base]["id"]]
    a, b, c, d = world.ci(server, "a"), world.ci(server, "b"), world.ci(base, "c"), world.ci(other, "d")
    assert world.rel("RUNS", a, b).status_code == 201
    assert world.rel("RUNS", a, c).status_code == 201
    assert refused(world.rel("RUNS", a, d)) == (409, "DOMAIN_CI_TYPE_MISMATCH")

    url, other_id = f"/rel-types/{created['id']}", world.types[other]["id"]
    grown = api.patch(url, {"roles": [{"role_slot": 2, "add_ci_type_ids": [other_id, other_id]}]}).json()
    assert grown["roles"][0] == created["roles"][0]
    assert grown["roles"][1]["allowed_ci_type_ids"] == [*created["roles"][1]["allowed_ci_type_ids"], other_id]
    assert grown in api.get("/rel-types").json()
    assert world.rel("RUNS", a, d).status_code == 201
    assert len(api.get("/rels", ci_id=a).json()) == 3
    assert api.patch(url, {"roles": [{"role_slot": 1, "add_ci_type_ids": [999999999]}]}).status_code == 404
    assert api.patch("/rel-types/999999999", {}).status_code == 404


# --- US-33


@pytest.mark.parametrize("direction, from_consumer, from_provider", [
    ("BOTH", True, True), ("TO_SLOT_1", False, True), ("TO_SLOT_2", True, False),
])
def test_impact_follows_the_direction(api, world, direction, from_consumer, from_provider):
    kind = world.ci_type("K")
    rel_type = world.rel_type("USES", [kind], [kind])
    assert rel_type["impact_direction"] == "BOTH"
    assert api.patch(f"/rel-types/{rel_type['id']}", {"impact_direction": direction}).status_code == 200
    consumer, provider = world.ci(kind, "consumer"), world.ci(kind, "provider")
    world.rel("USES", consumer, provider)
    assert (provider in impact(api, consumer)["impacted_ci_ids"]) is from_consumer
    assert (consumer in impact(api, provider)["impacted_ci_ids"]) is from_provider


def test_cycles_and_diamonds_end(api, world):
    kind = world.ci_type("K", is_service=True)
    world.rel_type("USES", [kind], [kind], impact_direction="TO_SLOT_1")
    a, b, c, d = (world.ci(kind, name) for name in "abcd")
    for one, two in ((b, a), (c, a), (d, b), (d, c), (a, d)):
        assert world.rel("USES", one, two).status_code == 201
    found = impact(api, a, max_depth=20)
    assert found["impacted_ci_ids"] == [a, b, c, d]
    assert {s["name"]: [p["name"] for p in s["path"]] for s in found["services"]} == {
        "a": ["a"], "b": ["a", "b"], "c": ["a", "c"], "d": ["a", "b", "d"],
    }


# --- US-31, US-32, US-34


def test_the_catalogue_has_the_service_model(world):
    assert SERVICE_TYPES <= {code for code, t in world.types.items() if t["is_service"]}
    assert not world.types["SERVICE_INSTANCE"]["is_service"] and not world.types["BUSINESS_APPLICATION"]["is_service"]
    assert {world.rel_types[c]["impact_direction"] for c in ("DELIVERED_BY", "INSTANCE_OF", "SUPPORTED_BY")} == {
        "TO_SLOT_1"
    }


@pytest.fixture
def stack(api, world):
    """From a business service to its database."""
    base = world.ci_type("BASE")
    support = world.rel_types["SUPPORTED_BY"]
    add = {"roles": [{"role_slot": 2, "add_ci_type_ids": [world.types[base]["id"]]}]}
    assert api.patch(f"/rel-types/{support['id']}", add).status_code == 200
    cis = {
        "service": world.ci("BUSINESS_SERVICE", "Mobility"), "instance": world.ci("SERVICE_INSTANCE", "Mobility prod"),
        "application": world.ci("BUSINESS_APPLICATION", "Portal"), "base": world.ci(base, "Orders DB"),
    }
    for code, one, two in (
        ("DELIVERED_BY", "service", "instance"), ("INSTANCE_OF", "instance", "application"),
        ("SUPPORTED_BY", "instance", "base"),
    ):
        response = world.rel(code, cis[one], cis[two])
        assert response.status_code == 201, response.text
    return cis


def test_a_database_reaches_the_offering(api, world, stack):
    gold = world.offering(stack["service"]).json()
    world.offering(stack["service"], "draft")
    api.patch(f"/offerings/{gold['id']}", {"status": "PUBLISHED"})
    found = impact(api, stack["base"])
    assert found["impacted_ci_ids"] == sorted([stack["base"], stack["instance"], stack["service"]])
    [service] = found["services"]
    assert (service["ci_id"], service["ci_type"]) == (stack["service"], "BUSINESS_SERVICE")
    assert [step["name"] for step in service["path"]] == ["Orders DB", "Mobility prod", "Mobility"]
    assert [(o["code"], o["availability_target"]) for o in service["offerings"]] == [(gold["code"], 99.95)]
    assert impact(api, stack["service"])["impacted_ci_ids"] == [stack["service"]]

    mcp_server.identity = Principal("mcp:test", "test", frozenset({"cmdb-reader"}))

    async def by_mcp():
        async with Client(mcp_server.mcp) as client:
            return (await client.call_tool("tool_analyze_change_impact", {"ci_id": stack["base"]})).data

    assert asyncio.run(by_mcp()) == found


def test_retired_cis_neither_appear_nor_pass_it_on(api, owner, stack):
    before = owner.execute(text("SELECT UTC_TIMESTAMP(6)")).scalar().isoformat()
    api.patch(f"/cis/{stack['instance']}", {"status": "RETIRED"})
    assert impact(api, stack["base"])["impacted_ci_ids"] == [stack["base"]]
    then = impact(api, stack["base"], as_of=before)
    assert [s["ci_id"] for s in then["services"]] == [stack["service"]]
    assert stack["service"] in impact(api, stack["instance"])["impacted_ci_ids"]  # it is the one asked about
    long_ago = impact(api, stack["base"], as_of="2026-02-01T00:00:00Z")  # before their first event
    assert long_ago["root_ci_id"] == stack["base"]


def test_catalogue_shows_published_offerings_of_active_services(api, world, stack):
    def listed():
        return {s["ci_id"]: [o["name"] for o in s["offerings"]] for s in api.get("/service-catalog").json()}

    planned = world.ci("TECHNOLOGY_SERVICE", "planned", active=False)
    for service in (stack["service"], planned):
        offering = world.offering(service, f"o{service}").json()
        assert offering["status"] == "DRAFT" and service not in listed()
        assert api.patch(f"/offerings/{offering['id']}", {"status": "PUBLISHED"}).status_code == 200
    assert listed()[stack["service"]] == [f"o{stack['service']}"]
    assert planned not in listed()
    [found] = api.get("/offerings", service_ci_id=stack["service"], status="PUBLISHED").json()
    assert api.patch(f"/offerings/{found['id']}", {"status": "RETIRED"}).status_code == 200
    assert stack["service"] not in listed()
    assert refused(api.patch(f"/offerings/{found['id']}", {"status": "PUBLISHED"})) == (
        409, "DOMAIN_INVALID_TRANSITION",
    )


def test_offerings_belong_to_services_and_have_a_level(world, stack):
    assert refused(world.offering(stack["base"])) == (409, "DOMAIN_NOT_A_SERVICE")
    assert world.offering(999999999).status_code == 404
    for wrong in ({"availability_target": 0}, {"availability_target": 100.1}, {"availability_target": 99.99999},
                  {"resolution_minutes": 0}, {"resolution_minutes": 10**12}, {"support_hours": None}):
        assert world.offering(stack["service"], **wrong).status_code == 422, wrong
    assert world.offering(stack["service"]).status_code == 201
    assert refused(world.offering(stack["service"])) == (409, "DOMAIN_DUPLICATE_KEY")


def test_a_type_created_by_the_previous_version_works(api, owner, world):
    """While upgrading, the old application writes only rel_role_type.allowed_ci_type_id."""
    kind, other = world.ci_type("K"), world.ci_type("O")
    code, type_id = f"OLD-{world.tag}", world.types[kind]["id"]
    owner.execute(text("INSERT INTO rel_type (code, name, description) VALUES (:c, 'o', 'o')"), {"c": code})
    for slot in (1, 2):
        owner.execute(
            text(
                "INSERT INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)"
                " SELECT id, :type, :slot, 'r', 'r' FROM rel_type WHERE code = :c"
            ),
            {"type": type_id, "slot": slot, "c": code},
        )
    owner.commit()
    world.rel_types[code] = found = next(t for t in api.get("/rel-types").json() if t["code"] == code)
    assert [r["allowed_ci_type_ids"] for r in found["roles"]] == [[type_id], [type_id]]
    assert world.rel(code, world.ci(kind, "a"), world.ci(kind, "b")).status_code == 201
    grown = api.patch(f"/rel-types/{found['id']}", {
        "roles": [{"role_slot": 2, "add_ci_type_ids": [world.types[other]["id"]]}],
    }).json()
    assert grown["roles"][1]["allowed_ci_type_ids"] == [type_id, world.types[other]["id"]]


def test_the_past_does_not_change_when_a_ci_is_retired_today(api, world):
    """The relation starts before the CIs were registered."""
    kind = world.ci_type("K")
    world.rel_type("USES", [kind], [kind])
    a, b = world.ci(kind, "a"), world.ci(kind, "b")
    world.rel("USES", a, b)
    assert impact(api, a, as_of="2026-06-01T00:00:00Z")["impacted_ci_ids"] == [a, b]
    api.patch(f"/cis/{b}", {"status": "RETIRED"})
    assert impact(api, a, as_of="2026-06-01T00:00:00Z")["impacted_ci_ids"] == [a, b]
