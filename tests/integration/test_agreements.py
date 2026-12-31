"""US-41: suppliers, agreements and the CIs they cover."""
from datetime import timedelta

import pytest

from app.schemas import utc_now

from .conftest import refused
from .test_changes import NEEDS_REF, PROTECTED, REF, set_policy


def day(days):
    return (utc_now().date() + timedelta(days=days)).isoformat()


@pytest.fixture
def supplier(api, tag):
    return api.create("/parties", {"kind": "SUPPLIER", "external_key": f"s-{tag}", "name": "ACME"})["id"]


@pytest.fixture
def agreement(api, supplier, tag):
    def create(name, start=-10, end=None, **fields):
        payload = {"code": f"{name}-{tag}", "name": name, "supplier_id": supplier, "start_date": day(start)}
        return api.create("/agreements", payload | ({} if end is None else {"end_date": day(end)}) | fields)["id"]

    return create


def ids(response):
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_status_and_expiry_by_day(api, agreement, supplier):
    expired, today, soon, later, forever, future = (
        agreement("expired", end=-1), agreement("today", end=0), agreement("soon", end=30), agreement("later", end=31),
        agreement("forever"), agreement("future", start=1, end=20),
    )
    assert ids(api.get("/agreements", supplier_id=supplier, expires_within_days=30)) == [today, soon, future]
    for status, expected in (
        ("ACTIVE", [today, soon, later, forever]), ("EXPIRED", [expired]), ("UPCOMING", [future]),
    ):
        assert ids(api.get("/agreements", supplier_id=supplier, status=status)) == expected
        assert {api.get(f"/agreements/{i}").json()["status"] for i in expected} == {status}
    page = api.get("/agreements", supplier_id=supplier, limit=4).json()
    rest = api.get("/agreements", supplier_id=supplier, limit=4, cursor=page["next_cursor"]).json()
    assert ([a["id"] for a in page["items"] + rest["items"]], rest["next_cursor"]) == (
        [expired, today, soon, later, forever, future], None,
    )


def test_critical_cis_without_an_agreement(api, ci, agreement, tag):
    covered, late, early, never, closed = (
        ci(name, criticality="CRITICAL") for name in ("covered", "late", "early", "never", "closed")
    )
    ci("minor", criticality="LOW")
    good, expired, future = agreement("good", end=0), agreement("expired", end=-1), agreement("future", start=1)
    assert api.post(f"/agreements/{good}/cis", {"ci_ids": [covered, closed]}).json()["added"] == [covered, closed]
    api.create(f"/agreements/{expired}/cis", {"ci_ids": [late]})
    api.create(f"/agreements/{future}/cis", {"ci_ids": [early]})
    assert api.post(f"/agreements/{good}/cis/{closed}/close", {}).status_code == 200
    critical = {"q": tag, "criticality": "CRITICAL"}
    assert ids(api.get("/cis", **critical, covered=False)) == [late, early, never, closed]
    assert ids(api.get("/cis", **critical, covered=True)) == [covered]
    assert ids(api.get("/cis", agreement_id=good)) == [covered]
    assert ids(api.get("/agreements", ci_id=covered)) == [good]
    assert api.get(f"/agreements/{good}").json()["cis"] == 1


def test_covering_again_adds_nothing(api, ci, agreement):
    one, two, contract = ci("one"), ci("two"), agreement("a")
    url = f"/agreements/{contract}/cis"
    assert api.create(url, {"ci_ids": [one]})["added"] == [one]
    assert api.create(url, {"ci_ids": [two, one, two]})["added"] == [two]
    assert api.create(url, {"ci_ids": [one, two]})["added"] == []
    assert api.post(f"{url}/{one}/close", {}).status_code == 200
    assert refused(api.post(f"{url}/{one}/close", {})) == (404, "DOMAIN_NOT_FOUND")
    assert api.create(url, {"ci_ids": [one]})["added"] == [one]
    assert refused(api.post(url, {"ci_ids": [999999999]})) == (404, "DOMAIN_NOT_FOUND")
    changes = [i["changes"] for i in api.get(f"/cis/{one}/history").json()["items"][:2]]
    code = api.get(f"/agreements/{contract}").json()["code"]
    assert changes == [{"agreement": {"from": None, "to": code}}, {"agreement": {"from": code, "to": None}}]


def test_an_agreement_is_with_an_active_supplier(api, ci, agreement, supplier, tag):
    payload = {"code": f"x-{tag}", "name": "x", "supplier_id": ci.team, "start_date": day(0)}
    ci("a")
    assert refused(api.post("/agreements", payload)) == (409, "DOMAIN_PARTY_KIND")
    past = payload | {"end_date": day(0), "start_date": day(-9)}
    for end in (0, -1):
        past["end_date"] = day(end)
        assert refused(api.post("/agreements", past)) == (409, "DOMAIN_PARTY_KIND")
        assert refused(api.post("/agreements", past | {"supplier_id": 999999999})) == (404, "DOMAIN_NOT_FOUND")
    contract = agreement("a", end=5)
    off = {"is_active": False}
    assert refused(api.patch(f"/parties/{supplier}", off)) == (409, "DOMAIN_PARTY_IN_USE")
    assert api.patch(f"/agreements/{contract}", {"end_date": day(-1)}).json()["status"] == "EXPIRED"
    assert api.patch(f"/parties/{supplier}", off).status_code == 200
    assert refused(api.patch(f"/agreements/{contract}", {"end_date": day(9)})) == (409, "DOMAIN_PARTY_INACTIVE")
    assert api.patch(f"/agreements/{contract}", {"name": "old one"}).json()["name"] == "old one"
    assert refused(api.post("/agreements", payload | {"supplier_id": supplier})) == (409, "DOMAIN_PARTY_INACTIVE")
    assert api.create("/agreements", past | {"supplier_id": supplier})["status"] == "EXPIRED"


def test_dates_in_order(api, agreement, supplier, tag):
    payload = {"code": f"x-{tag}", "name": "x", "supplier_id": supplier, "start_date": day(2), "end_date": day(1)}
    assert refused(api.post("/agreements", payload)) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    contract = agreement("a", end=5)
    assert refused(api.patch(f"/agreements/{contract}", {"start_date": day(6)})) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    one_day = api.create("/agreements", payload | {"end_date": day(2)})
    assert one_day["start_date"] == one_day["end_date"] == day(2)


def test_a_supplier_supports_but_does_not_own(api, ci, supplier):
    url = f"/cis/{ci('a')}/responsibles"
    assert refused(api.post(url, {"role": "OWNER", "party_id": supplier})) == (409, "DOMAIN_PARTY_KIND")
    assert api.post(url, {"role": "SUPPORT", "party_id": supplier}).status_code == 201


def test_a_protected_ci_enters_and_leaves_with_a_reference(api, ci, agreement):
    protected, contract = ci("p", **PROTECTED), agreement("a")
    url, payload = f"/agreements/{contract}/cis", {"ci_ids": [protected]}
    set_policy(api, True)
    try:
        assert refused(api.post(url, payload)) == NEEDS_REF
        assert api.post(url, payload, headers=REF).status_code == 201
        assert refused(api.post(f"{url}/{protected}/close", {})) == NEEDS_REF
        assert api.post(f"{url}/{protected}/close", {}, headers=REF).status_code == 200
    finally:
        set_policy(api, False)
