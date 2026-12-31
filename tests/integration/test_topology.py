"""US-39: the DAG and the anchors on a date."""
import pytest
from sqlalchemy import text

from .conftest import refused

OVERLAP = (409, "DOMAIN_TEMPORAL_OVERLAP")


@pytest.fixture
def func(api, tag):
    return lambda name, ci_id: api.create(
        "/functionalities", {"code": f"{name}-{tag}", "name": name, "anchor_ci_id": ci_id}
    )["id"]


def impacted(api, ci_id, as_of=None):
    params = {"as_of": as_of} if as_of else {}
    found = api.get(f"/impact/cis/{ci_id}", **params).json()["impacts"]
    return {f["functionality_name"]: f["anchor_ci_id"] for f in found}


def test_impact_uses_the_anchor_of_that_date(api, ci, func):
    a, b = ci("a"), ci("b")
    f = func("f", a)
    url = f"/functionalities/{f}"
    moved = api.patch(url, {"anchor_ci_id": b, "from_date": "2026-06-01T00:00:00"})
    assert (moved.status_code, moved.json()["anchor_ci_id"]) == (200, b)
    assert (impacted(api, a), impacted(api, b)) == ({}, {"f": b})
    may, june = "2026-05-31T23:59:59", "2026-06-01T00:00:00"
    assert (impacted(api, a, may), impacted(api, b, may)) == ({"f": a}, {})
    assert (impacted(api, a, june), impacted(api, b, june)) == ({}, {"f": b})

    assert refused(api.patch(url, {"anchor_ci_id": a, "from_date": "2026-05-01T00:00:00"})) == OVERLAP
    assert refused(api.patch(url, {"anchor_ci_id": a, "from_date": "2999-01-01T00:00:00"})) == OVERLAP
    assert api.patch(url, {"anchor_ci_id": 999999999}).status_code == 404
    assert api.patch(url, {"anchor_ci_id": b}).status_code == 200  # nothing to move
    assert impacted(api, a, may) == {"f": a}


def test_impact_uses_the_dag_of_that_date(api, ci, func):
    a, other = ci("a"), ci("other")
    parent, child = func("parent", other), func("child", a)
    edges = f"/functionalities/{parent}/edges"
    api.create(edges, {"child_functionality_id": child, "from_date": "2026-03-01T00:00:00"})
    assert refused(api.post(edges, {"child_functionality_id": child})) == (409, "DOMAIN_DUPLICATE_KEY")
    close = f"{edges}/{child}/close"
    assert refused(api.post(close, {"thru_date": "2026-03-01T00:00:00"})) == OVERLAP
    assert api.post(close, {"thru_date": "2026-05-01T00:00:00"}).status_code == 200
    assert api.post(close, {}).status_code == 404

    both = {"parent": other, "child": a}
    seen = [impacted(api, a, f"2026-{date}T00:00:00") for date in ("02-28", "04-01", "05-01")]
    assert seen == [{"child": a}, both, {"child": a}]
    names = [f["name"] for f in api.get(f"/functionalities/{child}/ancestors", as_of="2026-04-01T00:00:00").json()]
    assert names == ["parent"] and api.get(f"/functionalities/{child}/ancestors").json() == []

    assert refused(api.post(edges, {"child_functionality_id": child, "from_date": "2026-04-01T00:00:00"})) == OVERLAP
    assert api.post(edges, {"child_functionality_id": child}).status_code == 201
    assert impacted(api, a) == both


def test_there_is_no_cycle_on_any_date(api, ci, func):
    a = ci("a")
    one, two = func("one", a), func("two", a)
    api.create(f"/functionalities/{one}/edges", {"child_functionality_id": two, "from_date": "2026-01-01T00:00:00"})
    back = f"/functionalities/{two}/edges"
    cycle = (409, "DOMAIN_DAG_CYCLE_DETECTED")
    assert refused(api.post(back, {"child_functionality_id": one})) == cycle
    api.post(f"/functionalities/{one}/edges/{two}/close", {"thru_date": "2026-06-01T00:00:00"})
    assert refused(api.post(back, {"child_functionality_id": one, "from_date": "2026-05-01T00:00:00"})) == cycle
    assert api.post(back, {"child_functionality_id": one, "from_date": "2026-06-01T00:00:00"}).status_code == 201


def test_what_the_previous_version_writes_still_counts(api, owner, ci, tag):
    """While upgrading it knows neither functionality_anchor nor the dates of an edge."""
    a, b = ci("a"), ci("b")
    ids = []
    for name, ci_id in (("p", b), ("c", a)):
        ids.append(owner.execute(
            text("INSERT INTO functionality (code, name, anchor_ci_id) VALUES (:code, :name, :ci)"),
            {"code": f"{name}-{tag}", "name": name, "ci": ci_id},
        ).lastrowid)
    owner.execute(
        text("INSERT INTO functionality_edge (parent_functionality_id, child_functionality_id) VALUES (:p, :c)"),
        dict(zip("pc", ids)),
    )
    assert impacted(api, a) == {"p": b, "c": a}
    assert api.patch(f"/functionalities/{ids[1]}", {"anchor_ci_id": b}).status_code == 200
    assert impacted(api, a) == {} and impacted(api, a, "2026-01-01T00:00:00") == {"c": a}


def test_a_functionality_can_have_a_start(api, ci, tag):
    a, b = ci("a"), ci("b")
    new = {"code": f"F-{tag}", "name": "f", "anchor_ci_id": a}
    f = api.create("/functionalities", new | {"from_date": "2026-03-01T00:00:00"})
    assert (impacted(api, a, "2026-02-01T00:00:00"), impacted(api, a, "2026-03-01T00:00:00")) == ({}, {"f": a})
    moved = api.patch(f"/functionalities/{f['id']}", {"anchor_ci_id": b, "from_date": "2026-06-01T00:00:00"}).json()
    assert moved["from_date"] == "2026-06-01T00:00:00"
    event = api.get("/audit-events", object_type="functionality", object_id=f["id"]).json()["items"][0]
    assert event["after"]["from_date"] == "2026-06-01T00:00:00"
