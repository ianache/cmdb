from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.db.session import SessionLocal

from .conftest import error_code


@pytest.fixture
def func(api, catalog):
    def make(name):
        return api.create(
            "/functionalities",
            {"code": f"{name}-{catalog['tag']}", "name": name, "anchor_ci_id": catalog["cis"][0]},
        )["id"]

    return make


def link(api, parent, child):
    return api.post(f"/functionalities/{parent}/edges", {"child_functionality_id": child})


def ids(api, functionality, direction):
    return [f["id"] for f in api.get(f"/functionalities/{functionality}/{direction}").json()]


def test_functionality_needs_existing_anchor_and_unique_code(api, catalog, tag):
    missing = api.post("/functionalities", {"code": f"N-{tag}", "name": "n", "anchor_ci_id": 999999999})
    assert (missing.status_code, error_code(missing)) == (404, "DOMAIN_NOT_FOUND")
    again = api.post("/functionalities", {"code": f"F-{tag}", "name": "n", "anchor_ci_id": catalog["cis"][0]})
    assert again.status_code == 409


def test_diamond_is_allowed_and_each_node_appears_once(api, func):
    top, left, right, bottom = (func(n) for n in ("top", "left", "right", "bottom"))
    for parent, child in ((top, left), (top, right), (left, bottom), (right, bottom)):
        assert link(api, parent, child).status_code == 201
    assert sorted(ids(api, bottom, "ancestors")) == sorted([top, left, right])
    assert sorted(ids(api, top, "descendants")) == sorted([left, right, bottom])


def test_cycles_are_rejected(api, func):
    a, b, c = func("a"), func("b"), func("c")
    assert link(api, a, b).status_code == 201
    assert link(api, b, c).status_code == 201
    for parent, child in ((a, a), (b, a), (c, a)):
        response = link(api, parent, child)
        assert (response.status_code, error_code(response)) == (409, "DOMAIN_DAG_CYCLE_DETECTED")
    assert link(api, a, 999999999).status_code == 404


def test_concurrent_opposite_edges_cannot_form_a_cycle(admin, func):
    for attempt in range(5):
        a, b = func(f"x{attempt}"), func(f"y{attempt}")
        with ThreadPoolExecutor(2) as pool:
            codes = sorted(pool.map(lambda e: link(admin(), *e).status_code, [(a, b), (b, a)]))
        assert codes == [201, 409]


def test_epic_key_is_unique(api, tag):
    api.create("/epics", {"external_key": f"EP-{tag}", "title": "epic"})
    assert api.post("/epics", {"external_key": f"EP-{tag}", "title": "again"}).status_code == 409
    assert f"EP-{tag}" in [e["external_key"] for e in api.get("/epics").json()]


def test_user_story_and_acs_are_created_together(api, catalog, tag):
    epic = api.create("/epics", {"external_key": f"EP-{tag}", "title": "epic"})["id"]
    story = api.create(
        "/user-stories",
        {"external_key": f"US-{tag}", "title": "story", "functionality_id": catalog["functionality"],
         "epic_id": epic, "acceptance_criteria": [{"code": "AC-1", "description": "one"}]},
    )
    api.create(f"/user-stories/{story['id']}/acs", {"code": "AC-2", "description": "two"})
    assert [a["code"] for a in api.get(f"/user-stories/{story['id']}").json()["acceptance_criteria"]] == [
        "AC-1", "AC-2"]

    bad = api.post(
        "/user-stories",
        {"external_key": f"US2-{tag}", "title": "s", "functionality_id": catalog["functionality"],
         "epic_id": 999999999},
    )
    assert bad.status_code == 404


def test_test_case_survives_deleting_its_story(api, catalog, tag):
    story = api.create(
        "/user-stories",
        {"external_key": f"US-{tag}", "title": "s", "functionality_id": catalog["functionality"],
         "acceptance_criteria": [{"code": "AC-1", "description": "one"}]},
    )
    ac_id = story["acceptance_criteria"][0]["id"]
    case = {"code": f"TC-{tag}", "title": "tc", "functionality_id": catalog["functionality"]}
    unknown_ac = api.post("/test-cases", case | {"ac_ids": [999999999]})
    assert (unknown_ac.status_code, error_code(unknown_ac)) == (404, "DOMAIN_NOT_FOUND")
    created = api.create("/test-cases", case | {"ac_ids": [ac_id, ac_id]})

    with SessionLocal() as s, s.begin():
        s.execute(text("DELETE FROM user_story WHERE id = :id"), {"id": story["id"]})

    suite = api.get(f"/functionalities/{catalog['functionality']}/test-cases").json()
    assert [(t["id"], t["ac_ids"]) for t in suite] == [(created["id"], [])]
