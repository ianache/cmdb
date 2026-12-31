"""US-38: checks against reality."""
from datetime import timedelta

import pytest

from app.schemas import utc_now

from .conftest import refused


def ago(days):
    return (utc_now() - timedelta(days=days)).isoformat()


def overdue(api, tag, value=True):
    return [c["id"] for c in api.get("/cis", q=tag, overdue=value).json()["items"]]


def test_overdue_cis(api, ci, tag):
    """By default a critical CI is checked every 30 days and a low one every 365."""
    never, late, fresh, low, unknown = (
        ci(name, active=True, **({"criticality": level} if level else {}))
        for name, level in (("n", "LOW"), ("a", "CRITICAL"), ("f", "CRITICAL"), ("l", "LOW"), ("u", None))
    )
    planned = ci("planned", criticality="CRITICAL")
    for ci_id, days in ((late, 31), (fresh, 29), (low, 31), (unknown, 364)):
        api.create(f"/cis/{ci_id}/verifications", {"result": "MATCH", "verified_at": ago(days)})
    assert overdue(api, tag) == [never, late]
    assert overdue(api, tag, False) == [fresh, low, unknown, planned]
    for ci_id, is_overdue in ((never, True), (late, True), (fresh, False), (planned, False)):
        assert api.get(f"/cis/{ci_id}").json()["overdue"] is is_overdue
    seen = api.get(f"/cis/{late}").json()
    assert seen["last_verified_at"] and seen["verify_by"] < utc_now().isoformat()
    api.create(f"/cis/{late}/verifications", {"result": "MATCH"})
    assert overdue(api, tag) == [never]


def test_the_period_is_configurable(api, ci, tag):
    ci_id = ci("a", active=True, criticality="HIGH")
    api.create(f"/cis/{ci_id}/verifications", {"result": "MATCH", "verified_at": ago(50)})
    try:
        assert api.patch("/verification-policy", {"days": {"HIGH": 40}}).json()["days"]["HIGH"] == 40
        assert overdue(api, tag) == [ci_id]
    finally:
        assert api.patch("/verification-policy", {"days": {"HIGH": 90}}).status_code == 200
    assert overdue(api, tag) == []


def test_a_mismatch_leaves_what_differs(api, ci):
    ci_id = ci("a", environment="TEST")
    differences = [{"attribute": "environment", "found": "STAGING"}, {"attribute": "other", "found": "two disks"}]
    done = api.create(f"/cis/{ci_id}/verifications", {"result": "MISMATCH", "differences": differences})
    repeated = api.create(f"/cis/{ci_id}/verifications", {"result": "MISMATCH", "differences": differences[:1]})
    assert repeated["discrepancy_ids"] == done["discrepancy_ids"][:1]
    environment, other = done["discrepancy_ids"]
    assert api.get(f"/cis/{ci_id}").json()["environment"] == "TEST"
    note = {"note": "seen on site"}
    assert refused(api.post(f"/discrepancies/{other}/resolve", note | {"resolution": "ACCEPT"})) == (
        409, "DOMAIN_NOT_AN_ATTRIBUTE",
    )
    for case, resolution in ((other, "FIXED"), (environment, "ACCEPT")):
        assert api.post(f"/discrepancies/{case}/resolve", note | {"resolution": resolution}).status_code == 200
    assert api.get(f"/cis/{ci_id}").json()["environment"] == "STAGING"
    assert api.get("/discrepancies", ci_id=ci_id).json()["items"] == []
    history = api.get(f"/cis/{ci_id}/verifications").json()
    assert [v["result"] for v in history] == ["MISMATCH", "MISMATCH"]


@pytest.mark.parametrize("wrong", [
    {"result": "MATCH", "differences": [{"attribute": "name", "found": "x"}]},
    {"result": "MISMATCH"},
    {"result": "MISMATCH", "differences": [{"attribute": "environment", "found": "MARS"}]},
    {"result": "MISMATCH", "differences": [{"attribute": "status", "found": "ACTIVE"}]},
    {"result": "MISMATCH", "differences": [{"attribute": "name", "found": "x" * 201}]},
    {"result": "MISMATCH", "differences": [{"attribute": "name", "found": "x"}, {"attribute": "name", "found": "y"}]},
])
def test_bad_verifications(api, ci, wrong):
    assert api.post(f"/cis/{ci('a')}/verifications", wrong).status_code == 422


def test_dates(api, ci):
    url = f"/cis/{ci('a')}/verifications"
    assert refused(api.post(url, {"result": "MATCH", "verified_at": ago(-1)})) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    assert api.post("/cis/999999999/verifications", {"result": "MATCH"}).status_code == 404


def test_a_difference_differs(api, ci):
    same = {"result": "MISMATCH", "differences": [{"attribute": "name", "found": "a"}]}
    assert refused(api.post(f"/cis/{ci('a')}/verifications", same)) == (409, "DOMAIN_NOTHING_DIFFERS")
