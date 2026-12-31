"""US-43: findings of external tools on CIs."""
import pytest

from .conftest import refused
from .test_changes import PROTECTED, set_policy


@pytest.fixture
def source(api, tag):
    return api.create("/sources", {"code": f"scan-{tag}", "name": "scan"})["code"]


@pytest.fixture
def report(api, source):
    def send(*items, code=source):
        base = {"title": "Old TLS", "severity": "HIGH", "status": "OPEN"}
        return api.post(f"/sources/{code}/findings", {"items": [base | item for item in items]})

    return send


def summary(response):
    assert response.status_code == 200, response.text
    return {name: count for name, count in response.json()["summary"].items() if count}


def found(api, **params):
    return [(f["finding_key"], f["ci"]["id"]) for f in api.get("/findings", **params).json()["items"]]


def test_reporting_twice_does_not_repeat(api, ci, report, source):
    one, two = ci("one"), ci("two")
    items = [{"finding_key": "V-1", "ci_id": two}, {"finding_key": "V-1", "ci_id": one}]
    assert summary(report(*items)) == {"created": 2}
    assert summary(report(*items)) == {"unchanged": 2}
    assert sorted(found(api, source=source)) == [("V-1", one), ("V-1", two)]
    items[0] |= {"severity": "CRITICAL", "reference": "CVE-2026-1", "url": "https://example.org/1"}
    assert summary(report(*items)) == {"updated": 1, "unchanged": 1}
    assert summary(report(items[0] | {"reference": None, "url": None})) == {"unchanged": 1}  # it says nothing
    [seen] = api.get("/findings", ci_id=two).json()["items"]
    assert (seen["severity"], seen["reference"], seen["url"]) == ("CRITICAL", "CVE-2026-1", "https://example.org/1")
    assert seen["last_reported_at"] > seen["first_reported_at"]
    events = api.get("/audit-events", object_type="finding", object_id=seen["id"]).json()["items"]
    assert [e["action"] for e in events] == ["update", "create"]


def test_only_the_open_ones_by_default(api, ci, report, source):
    ci_id = ci("a")
    report(*({"finding_key": s, "ci_id": ci_id, "status": s} for s in ("OPEN", "ACCEPTED", "FIXED", "FALSE_POSITIVE")))
    assert found(api, ci_id=ci_id) == [("OPEN", ci_id)]
    assert len(found(api, ci_id=ci_id, open=False)) == 3
    assert summary(report({"finding_key": "OPEN", "ci_id": ci_id, "status": "FIXED"})) == {"updated": 1}
    assert found(api, ci_id=ci_id) == []
    closed = {f["finding_key"]: f["closed_at"] for f in api.get("/findings", ci_id=ci_id, open=False).json()["items"]}
    assert closed["OPEN"]
    report({"finding_key": "OPEN", "ci_id": ci_id})
    [again] = api.get("/findings", ci_id=ci_id).json()["items"]
    assert again["closed_at"] is None


def test_by_who_answers_for_the_ci(api, ci, report, tag):
    owned, other = ci("owned", active=True), ci("other")
    helper = api.create("/parties", {"kind": "TEAM", "external_key": f"h-{tag}", "name": "help"})["id"]
    api.create(f"/cis/{owned}/responsibles", {"role": "SUPPORT", "party_id": helper})
    report({"finding_key": "1", "ci_id": owned}, {"finding_key": "2", "ci_id": other, "severity": "LOW"})
    assert found(api, party_id=ci.team) == found(api, party_id=helper) == [("1", owned)]
    assert found(api, party_id=helper, responsible_role="OWNER") == []
    assert found(api, ci_id=other, severity="LOW") == [("2", other)]
    assert found(api, ci_id=other, severity="HIGH") == []
    assert api.get("/findings", responsible_role="OWNER").status_code == 422
    [seen] = api.get("/findings", ci_id=owned).json()["items"]
    assert (seen["ci"]["name"], seen["ci"]["owner"]) == ("owned", {"party_id": ci.team, "name": "team"})


def test_the_ci_by_its_key(api, ci, report, source, tag):
    ci_id = ci("host")
    assert summary(report({"finding_key": "1", "ci_key": f"HOST-{tag}"})) == {"created": 1}
    load = [{"source_key": "serial-9", "external_key": f"host-{tag}", "ci_type": ci.type_code, "name": "host"}]
    assert api.post(f"/sources/{source}/loads", {"items": load}).status_code == 200
    assert summary(report({"finding_key": "2", "ci_key": "serial-9"})) == {"created": 1}
    assert found(api, source=source) == [("1", ci_id), ("2", ci_id)]


def test_bad_reports_leave_nothing(api, ci, report, source, tag):
    ci_id = ci("host")
    good = {"finding_key": "1", "ci_id": ci_id}
    for bad in (
        {"finding_key": "2", "ci_key": "nope"}, {"finding_key": "2", "ci_id": 999999999},
        {"finding_key": "2", "ci_key": f"hóst-{tag}"}, {"finding_key": "1", "ci_key": f"host-{tag}"},
    ):
        assert refused(report(good, bad)) == (422, "DOMAIN_LOAD_REJECTED")
    assert found(api, source=source) == []
    assert report({"finding_key": "1"}).status_code == 422
    assert report(good | {"ci_key": "x"}).status_code == 422
    assert report(good | {"url": "javascript:alert(1)"}).status_code == 422
    assert report(good | {"severity": "HUGE"}).status_code == 422
    assert report(good | {"title": "  "}).status_code == 422
    assert refused(report(good, code="MANUAL")) == (422, "DOMAIN_LOAD_REJECTED")  # it would block edits by hand
    assert refused(report(good, code="nope")) == (404, "DOMAIN_NOT_FOUND")


def test_an_observation_needs_no_change_reference(api, ci, report):
    protected = ci("p", **PROTECTED)
    set_policy(api, True)
    try:
        assert summary(report({"finding_key": "1", "ci_id": protected})) == {"created": 1}
    finally:
        set_policy(api, False)
