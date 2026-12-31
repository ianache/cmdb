"""US-42: which data each CI handles, and whether it is protected accordingly."""
from uuid import uuid4

import pytest

from .conftest import refused
from .test_changes import NEEDS_REF, PROTECTED, set_policy


@pytest.fixture
def data(api, ci, tag):
    """data(name, classification) creates an information asset; data.link(ci, asset) says the CI handles it."""
    [asset_type] = [t["id"] for t in api.get("/ci-types").json() if t["code"] == "INFORMATION_ASSET"]
    [handles] = [t for t in api.get("/rel-types").json() if t["code"] == "HANDLES_DATA"]
    allowed = {"roles": [{"role_slot": 1, "add_ci_type_ids": [ci.type_id]}]}
    assert api.patch(f"/rel-types/{handles['id']}", allowed).status_code == 200
    slots = {r["role_slot"]: r["id"] for r in handles["roles"]}

    def create(name, classification=None):
        payload = {"ci_type_id": asset_type, "external_key": f"{name}-{tag}", "name": name}
        return api.create("/cis", payload | ({"classification": classification} if classification else {}))["id"]

    def link(ci_id, asset, start="2026-01-01T00:00:00"):
        return api.post("/rels", {
            "guid": str(uuid4()), "rel_type_id": handles["id"], "from_date": start,
            "roles": [{"role_slot": s, "rel_role_type_id": slots[s], "ci_id": i} for s, i in ((1, ci_id), (2, asset))],
        })

    create.link, create.rel_type = link, handles
    return create


def seen(api, ci_id):
    found = api.get(f"/cis/{ci_id}").json()
    return found["data_classification"], found["underclassified"]


def _now(owner):
    return owner.exec_driver_sql("SELECT UTC_TIMESTAMP(6)").scalar().isoformat()


def warned(api, tag, value=True):
    return [c["id"] for c in api.get("/cis", q=tag, underclassified=value).json()["items"]]


def test_a_ci_below_its_data_is_warned_about(api, ci, data, tag):
    low, same = ci("low", classification="INTERNAL"), ci("same", classification="RESTRICTED")
    none, idle = ci("none"), ci("idle")
    public, secret, unknown = data("public", "PUBLIC"), data("secret", "CONFIDENTIAL"), data("unknown")
    for ci_id, asset in ((low, public), (low, secret), (same, secret), (none, public), (idle, unknown)):
        assert data.link(ci_id, asset).status_code == 201
    assert seen(api, low) == ("CONFIDENTIAL", True)
    assert seen(api, same) == ("CONFIDENTIAL", False)
    assert seen(api, none) == ("PUBLIC", True)
    assert seen(api, idle) == (None, False)
    assert warned(api, tag) == [low, none]
    assert warned(api, tag, False) == [same, idle, public, secret, unknown]
    listed = api.get(f"/cis/{low}/information").json()
    assert [(d["id"], d["classification"]) for d in listed] == [(public, "PUBLIC"), (secret, "CONFIDENTIAL")]
    assert api.patch(f"/cis/{low}", {"classification": "CONFIDENTIAL"}).json()["underclassified"] is False


def test_the_warning_follows_the_data(api, ci, data, tag):
    host, asset = ci("host", classification="INTERNAL"), data("a", "INTERNAL")
    rel = data.link(host, asset).json()["guid"]
    assert warned(api, tag) == []
    api.patch(f"/cis/{asset}", {"classification": "RESTRICTED"})
    assert warned(api, tag) == [host]
    api.patch(f"/cis/{asset}", {"status": "RETIRED"})
    assert (warned(api, tag), api.get(f"/cis/{host}/information").json()) == ([], [])
    api.patch(f"/cis/{asset}", {"status": "PLANNED"})
    assert warned(api, tag) == [host]
    assert api.post(f"/rels/{rel}/close", {"thru_date": "2026-02-01T00:00:00"}).status_code == 200
    assert seen(api, host) == (None, False)


def test_the_warning_on_a_date(api, owner, ci, data):
    """With the relations, the data and the CI as they were."""
    host, asset = ci("host", classification="INTERNAL"), data("a", "INTERNAL")
    data.link(host, asset)
    unlinked = "2025-12-31T00:00:00"
    moments = [_now(owner)]
    for asset_change in ({"classification": "RESTRICTED"}, {"status": "RETIRED"}):
        api.patch(f"/cis/{asset}", asset_change)
        moments.append(_now(owner))
    api.patch(f"/cis/{asset}", {"status": "PLANNED"})
    api.patch(f"/cis/{host}", {"classification": "RESTRICTED"})
    assert refused(api.get(f"/cis/{host}", as_of=unlinked))[0] == 404
    then = [api.get(f"/cis/{host}", as_of=at).json() for at in moments]
    assert [(c["data_classification"], c["underclassified"]) for c in then] == [
        ("INTERNAL", False), ("RESTRICTED", True), (None, False),
    ]
    assert seen(api, host) == ("RESTRICTED", False)
    assert api.get(f"/cis/{host}", as_of=_now(owner)).json() == api.get(f"/cis/{host}").json()


def test_only_data_relations_count(api, ci, data, catalog, tag):
    assert data.rel_type["handles_data"] is True
    assert [t["handles_data"] for t in api.get("/rel-types").json() if t["id"] == catalog["rel_type"]] == [False]
    roles = [
        {"role_slot": s, "allowed_ci_type_ids": [ci.type_id], "name": "r", "description": "r"} for s in (1, 2)
    ]
    own = api.create("/rel-types", {
        "code": f"D-{tag}", "name": "d", "description": "d", "handles_data": True, "roles": roles,
    })
    one, two = ci("one"), ci("two", classification="PUBLIC")
    slots = {r["role_slot"]: r["id"] for r in own["roles"]}
    api.create("/rels", {
        "guid": str(uuid4()), "rel_type_id": own["id"], "from_date": "2026-01-01T00:00:00",
        "roles": [{"role_slot": s, "rel_role_type_id": slots[s], "ci_id": i} for s, i in ((1, one), (2, two))],
    })
    assert warned(api, tag) == [one]


def test_a_change_reaches_the_data_and_not_the_other_way(api, ci, data):
    host, asset = ci("host"), data("a", "INTERNAL")
    data.link(host, asset)
    assert set(api.get(f"/impact/cis/{host}").json()["impacted_ci_ids"]) == {host, asset}
    assert api.get(f"/impact/cis/{asset}").json()["impacted_ci_ids"] == [asset]


def test_linking_data_to_a_protected_ci_needs_a_reference(api, ci, data):
    protected, asset = ci("p", **PROTECTED), data("a", "INTERNAL")
    set_policy(api, True)
    try:
        assert refused(data.link(protected, asset)) == NEEDS_REF
    finally:
        set_policy(api, False)
