"""US-35: the external change behind each write."""
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from .conftest import refused, rel_payload, supersede_payload

PROTECTED = {"environment": "PRODUCTION", "criticality": "CRITICAL"}
REF = {"X-Change-Ref": "CHG-1"}
NEEDS_REF = (422, "DOMAIN_CHANGE_REF_REQUIRED")


def set_policy(api, required):
    rules = [PROTECTED | {"required": required}]
    response = api.patch("/change-policy", {"rules": rules})
    assert response.status_code == 200, response.text
    return response.json()["rules"]


@pytest.fixture
def policy(api):
    set_policy(api, True)
    yield
    set_policy(api, False)


@pytest.fixture
def protected(api, ci):
    """Made before the policy asks for anything."""
    created = ci("protected", active=True, **PROTECTED)
    set_policy(api, True)
    yield created
    set_policy(api, False)


def test_nothing_needs_a_reference_until_the_policy_says_so(api, ci):
    assert not any(rule["required"] for rule in api.get("/change-policy").json()["rules"])
    assert len(set_policy(api, False)) == 16
    assert api.patch(f"/cis/{ci('a', **PROTECTED)}", {"name": "b"}).status_code == 200


def test_a_protected_ci_needs_a_reference(api, protected):
    url = f"/cis/{protected}"
    assert refused(api.patch(url, {"name": "b"})) == NEEDS_REF
    assert refused(api.patch(url, {"name": "b"}, headers={"X-Change-Ref": "  "})) == NEEDS_REF
    assert api.get(url).json()["name"] == "protected"
    assert api.patch(url, {"name": "b"}, headers=REF).status_code == 200
    event = api.get("/audit-events", object_type="ci", object_id=protected).json()["items"][0]
    assert (event["change_ref"], event["emergency"]) == ("CHG-1", False)
    assert api.get(f"{url}/history").json()["items"][0]["change_ref"] == "CHG-1"
    assert api.patch(url, {"name": "c"}, headers={"X-Change-Ref": "x" * 129}).status_code == 422


def test_there_is_no_way_around(api, ci, protected, tag):
    """Neither lowering it first nor going through what hangs from it."""
    other = ci("other")
    assert refused(api.patch(f"/cis/{protected}", {"criticality": "LOW"})) == NEEDS_REF
    assert refused(api.patch(f"/cis/{other}", PROTECTED)) == NEEDS_REF
    new = {"ci_type_id": ci.type_id, "external_key": f"new-{tag}", "name": "new"} | PROTECTED
    assert refused(api.post("/cis", new)) == NEEDS_REF
    holder = {"role": "SUPPORT", "party_id": ci.team}
    assert refused(api.post(f"/cis/{protected}/responsibles", holder)) == NEEDS_REF
    api.create(f"/cis/{other}/responsibles", holder)
    assert api.post(f"/cis/{protected}/responsibles", holder, headers=REF).status_code == 201
    assert refused(api.post(f"/cis/{protected}/responsibles/SUPPORT/close", {})) == NEEDS_REF
    anchored = {"code": f"F-{tag}", "name": "f", "anchor_ci_id": protected}
    assert refused(api.post("/functionalities", anchored)) == NEEDS_REF
    elsewhere = api.create("/functionalities", anchored | {"anchor_ci_id": other})["id"]
    assert refused(api.patch(f"/functionalities/{elsewhere}", {"anchor_ci_id": protected})) == NEEDS_REF


def test_relations_need_it_if_either_end_does(api, catalog):
    payload = rel_payload(catalog)
    api.create("/rels", payload)
    api.patch(f"/cis/{catalog['cis'][1]}", PROTECTED)
    set_policy(api, True)
    try:
        for path, body in (
            ("/rels", rel_payload(catalog, from_date="2027-01-01T00:00:00")),
            (f"/rels/{payload['guid']}/close", {"thru_date": "2026-05-01T00:00:00"}),
            (f"/rels/{payload['guid']}/supersede", supersede_payload(catalog)),
        ):
            assert refused(api.post(path, body)) == NEEDS_REF, path
        done = api.post(f"/rels/{payload['guid']}/supersede", supersede_payload(catalog), headers=REF)
        assert done.status_code == 200, done.text
    finally:
        set_policy(api, False)


def test_an_emergency_goes_ahead_and_stays_pending(api, protected, tag):
    headers = {"X-Change-Emergency": "true", "X-Change-Reason": "outage", "X-Request-ID": f"req-{tag}"}
    assert api.patch(f"/cis/{protected}", {"name": "b"}, headers=headers).status_code == 200
    emergency = api.get("/emergency-changes", pending=True).json()["items"][0]
    assert (emergency["ci_ids"], emergency["reason"], emergency["change_ref"]) == ([protected], "outage", None)

    url, ref = f"/emergency-changes/{emergency['id']}/regularize", {"change_ref": f"CHG-{tag}"}
    assert api.get("/audit-events", change_ref=ref["change_ref"]).json()["items"] == []
    assert api.post(url, {"change_ref": " "}).status_code == 422
    done = api.post(url, ref).json()
    assert (done["change_ref"], done["regularized_by"]) == (ref["change_ref"], "test-admin")
    assert refused(api.post(url, ref)) == (409, "DOMAIN_ALREADY_RESOLVED")
    assert emergency["id"] not in [e["id"] for e in api.get("/emergency-changes", pending=True).json()["items"]]
    assert emergency["id"] in [e["id"] for e in api.get("/emergency-changes", pending=False).json()["items"]]
    events = api.get("/audit-events", change_ref=ref["change_ref"]).json()["items"]
    assert [(e["object_type"], e["object_id"], e["emergency"]) for e in events] == [("ci", str(protected), True)]


def test_an_emergency_that_needed_nothing_leaves_nothing_pending(api, policy, ci):
    before = api.get("/emergency-changes").json()["items"][:1]
    headers = {"X-Change-Emergency": "true"}
    assert api.patch(f"/cis/{ci('free')}", {"name": "b"}, headers=headers).status_code == 200
    with_ref = headers | REF
    protected = {"X-Change-Ref": "CHG-9"}
    url = f"/cis/{ci('soon')}"
    assert api.patch(url, PROTECTED, headers=protected).status_code == 200
    assert api.patch(url, {"name": "c"}, headers=with_ref).status_code == 200
    assert api.get("/emergency-changes").json()["items"][:1] == before


def test_a_ci_that_becomes_protected_meanwhile_counts(api, policy, admin, owner, ci, tag):
    """The new functionality waits for the change that is protecting its CI, and then sees it."""
    ci_id = ci("a")
    with owner.engine.connect().execution_options(isolation_level="READ COMMITTED") as other:
        other.execute(
            text("UPDATE ci SET environment = 'PRODUCTION', criticality = 'CRITICAL' WHERE id = :id"), {"id": ci_id}
        )
        with ThreadPoolExecutor(1) as pool:
            anchored = {"code": f"F-{tag}", "name": "f", "anchor_ci_id": ci_id}
            answer = pool.submit(admin().post, "/functionalities", anchored)
            time.sleep(0.7)
            other.commit()
            assert refused(answer.result()) == NEEDS_REF


def test_regularizing_one_emergency_leaves_the_other(api, protected, tag):
    headers = {"X-Change-Emergency": "true", "X-Request-ID": f"same-{tag}"}
    for name in "bc":
        api.patch(f"/cis/{protected}", {"name": name}, headers=headers)
    [last, _] = api.get("/emergency-changes", pending=True, limit=2).json()["items"]
    api.post(f"/emergency-changes/{last['id']}/regularize", {"change_ref": f"CHG-{tag}"})
    [event] = api.get("/audit-events", change_ref=f"CHG-{tag}").json()["items"]
    assert event["after"]["name"] == "c"
