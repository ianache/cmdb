"""Every write leaves an event, in the same transaction (US-22)."""
import json
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal, get_db
from app.db.tx import idempotent_write
from app.domain.context import Principal, WriteContext
from app.schemas import CiTypeInput
from app.services import catalog_service

from .conftest import error_code, rel_payload, supersede_payload


def events(object_type, object_id):
    with SessionLocal() as session:
        rows = session.execute(
            text("SELECT * FROM audit_event WHERE object_type = :t AND object_id = :i ORDER BY id"),
            {"t": object_type, "i": str(object_id)},
        ).mappings()
        return [
            dict(r) | {k: json.loads(r[k]) if r[k] else None for k in ("before_json", "after_json")} for r in rows
        ]


def test_update_stores_who_what_and_why(as_user, catalog):
    ci = catalog["cis"][0]
    editor = as_user("ana", "cmdb-editor")
    response = editor.patch(
        f"/cis/{ci}", {"status": "RETIRED"},
        headers={"X-Change-Reason": "Migración a la nube".encode(), "X-Request-ID": "req-1"},
    )
    assert response.status_code == 200, response.text
    created, updated = events("ci", ci)
    assert (created["action"], created["actor"], created["before_json"]) == ("create", "test-admin", None)
    assert created["after_json"]["external_key"] == f"ci{catalog['ci_types'][0]}-{catalog['tag']}"
    assert (updated["action"], updated["actor"], updated["actor_name"]) == ("update", "ana", "ana")
    assert (updated["channel"], updated["reason"]) == ("REST", "Migración a la nube")
    assert updated["request_id"] == "req-1"
    assert (updated["before_json"]["status"], updated["after_json"]["status"]) == ("PLANNED", "RETIRED")


def test_supersede_records_the_closed_and_the_new_relation(api, catalog):
    old = api.create("/rels", rel_payload(catalog))["guid"]
    new = api.post(f"/rels/{old}/supersede", supersede_payload(catalog)).json()["new_guid"]
    assert [e["action"] for e in events("rel", old)] == ["create", "close"]
    assert events("rel", old)[1]["after_json"] == {"thru_date": "2026-06-01T00:00:00"}
    [created] = events("rel", new)
    assert [r["ci_id"] for r in created["after_json"]["roles"]] == catalog["cis"]


def test_retries_and_failures_leave_no_extra_events(api, catalog):
    payload, key = rel_payload(catalog), uuid4().hex
    assert api.post("/rels", payload, key).status_code == 201
    assert api.post("/rels", payload, key).status_code == 201
    assert len(events("rel", payload["guid"])) == 1

    overlapping = rel_payload(catalog)
    assert api.post("/rels", overlapping).status_code == 409
    assert events("rel", overlapping["guid"]) == []


def test_another_user_cannot_replay_a_key(as_user, catalog):
    payload, key = rel_payload(catalog), uuid4().hex
    assert as_user("ana", "cmdb-editor").post("/rels", payload, key).status_code == 201
    other = as_user("luis", "cmdb-editor").post("/rels", payload, key)
    assert (other.status_code, error_code(other)) == (409, "IDEMPOTENCY_KEY_REUSED")


def test_functionality_and_story_history(api, catalog):
    parent, tag = catalog["functionality"], catalog["tag"]
    child = api.create("/functionalities", {"code": f"C-{tag}", "name": "c", "anchor_ci_id": catalog["cis"][0]})["id"]
    api.create(f"/functionalities/{parent}/edges", {"child_functionality_id": child})
    assert [e["action"] for e in events("functionality", parent)] == ["create", "link_child"]
    story = api.create("/user-stories", {"external_key": f"US-{tag}", "title": "s", "functionality_id": child})["id"]
    api.create(f"/user-stories/{story}/acs", {"code": "1", "description": "a"})
    assert [e["action"] for e in events("user_story", story)] == ["create", "add_acceptance_criteria"]


@pytest.mark.parametrize("key", [None, "k" * 20])
def test_a_write_that_records_nothing_is_rolled_back(tag, key):
    context = WriteContext(Principal("dev", None, frozenset({"cmdb-admin"})), "REST", "req")
    key = key and key + tag

    def forgetful(session):
        session.execute(text("INSERT INTO ci_type (code, name) VALUES (:c, 'x')"), {"c": f"Q-{tag}"})
        return {}

    with pytest.raises(RuntimeError, match="audit"):
        idempotent_write(forgetful, context=context, key=key, endpoint="test", payload={})
    with SessionLocal() as session:
        assert not session.execute(text("SELECT 1 FROM ci_type WHERE code = :c"), {"c": f"Q-{tag}"}).first()


def test_a_service_cannot_write_outside_the_write_path(tag):
    with SessionLocal() as session, pytest.raises(RuntimeError, match="context"):
        catalog_service.create_ci_type(session, CiTypeInput(code=f"W-{tag}", name="w"))


def test_audit_query_filters_and_pages(as_user, catalog):
    ci = catalog["cis"][0]
    actor = f"ana-{catalog['tag']}"
    for i in range(3):
        assert as_user(actor, "cmdb-editor").patch(f"/cis/{ci}", {"name": f"n{i}"}).status_code == 200
    auditor = as_user("aud", "cmdb-auditor")

    first = auditor.get("/audit-events", actor=actor, limit=2).json()
    assert [e["after"]["name"] for e in first["items"]] == ["n2", "n1"]
    second = auditor.get("/audit-events", actor=actor, limit=2, cursor=first["next_cursor"]).json()
    assert [e["after"]["name"] for e in second["items"]] == ["n0"]
    assert second["next_cursor"] is None

    history = auditor.get("/audit-events", object_type="ci", object_id=ci).json()["items"]
    assert [e["action"] for e in history] == ["update"] * 3 + ["create"]
    middle = first["items"][1]["occurred_at"]
    assert len(auditor.get("/audit-events", actor=actor, **{"from": middle}).json()["items"]) == 2
    assert len(auditor.get("/audit-events", actor=actor, to=middle).json()["items"]) == 2
    assert auditor.get("/audit-events", limit=201).status_code == 422


def test_every_kind_of_write_records_its_content(api, catalog):
    """The event holds what the API answered, or at least what identifies the object."""
    tag, func = catalog["tag"], catalog["functionality"]
    ci_type = api.create("/ci-types", {"code": f"K-{tag}", "name": "k"})
    rel_type = next(t for t in api.get("/rel-types").json() if t["id"] == catalog["rel_type"])
    epic = api.create("/epics", {"external_key": f"E-{tag}", "title": "e"})
    story = api.create("/user-stories", {
        "external_key": f"US-{tag}", "title": "s", "functionality_id": func, "epic_id": epic["id"],
        "acceptance_criteria": [{"code": "1", "description": "a"}]})
    ac = story["acceptance_criteria"][0]["id"]
    case = {"code": f"TC-{tag}", "title": "t", "functionality_id": func, "ac_ids": [ac], "steps_ref": "ref"}
    case_id = api.create("/test-cases", case)["id"]
    for kind, content in (
        ("ci_type", ci_type), ("rel_type", rel_type), ("epic", epic), ("user_story", story),
        ("test_case", case | {"id": case_id}),
    ):
        [event] = events(kind, content["id"])
        assert (event["action"], event["before_json"], event["after_json"]) == ("create", None, content)

    guid = api.create("/rels", rel_payload(catalog))["guid"]
    api.post(f"/rels/{guid}/close", {"thru_date": "2026-03-01T00:00:00"})
    closed = events("rel", guid)[-1]
    assert (closed["before_json"], closed["after_json"]) == ({"thru_date": None}, {"thru_date": "2026-03-01T00:00:00"})


def test_the_session_of_a_route_cannot_write(tag):
    for session in get_db():
        for _ in range(2):  # also after a commit
            with pytest.raises(OperationalError, match="READ ONLY"):
                session.execute(text("INSERT INTO ci_type (code, name) VALUES (:c, 'x')"), {"c": f"D-{tag}"})
            session.rollback()
            session.commit()
