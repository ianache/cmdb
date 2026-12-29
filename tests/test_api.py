"""Integration tests: need MySQL 8.0 with db/migrations applied (see README)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import SessionLocal
from app.main import app

client = TestClient(app)


@pytest.fixture
def catalog():
    """A relation type with two typed slots, one CI for each, and a functionality on the first."""
    tag = uuid4().hex[:12]
    with SessionLocal() as s, s.begin():
        def insert(sql, **params):
            return s.execute(text(sql), params).lastrowid

        types = [insert("INSERT INTO ci_type (code, name) VALUES (:c, :c)", c=f"T{i}-{tag}") for i in (1, 2)]
        cis = [
            insert("INSERT INTO ci (ci_type_id, external_key, name) VALUES (:t, :k, :k)", t=t, k=f"ci{t}-{tag}")
            for t in types
        ]
        rel_type = insert("INSERT INTO rel_type (code, name, description) VALUES (:c, :c, :c)", c=f"R-{tag}")
        role_types = [
            insert(
                "INSERT INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)"
                " VALUES (:r, :t, :slot, 'role', 'role')",
                r=rel_type, t=t, slot=slot,
            )
            for slot, t in enumerate(types, start=1)
        ]
        insert("INSERT INTO functionality (code, name, anchor_ci_id) VALUES (:c, :c, :ci)", c=f"F-{tag}", ci=cis[0])
    return {"tag": tag, "cis": cis, "rel_type": rel_type, "role_types": role_types}


def roles(catalog, cis=None):
    return [
        {"role_slot": slot, "rel_role_type_id": rt, "ci_id": ci}
        for slot, rt, ci in zip((1, 2), catalog["role_types"], cis or catalog["cis"])
    ]


def rel_payload(catalog, **overrides):
    return {
        "guid": str(uuid4()),
        "rel_type_id": catalog["rel_type"],
        "from_date": "2026-01-01T00:00:00",
        "roles": roles(catalog),
    } | overrides


def post(path, payload, key=None):
    return client.post(f"/api/v1{path}", json=payload, headers={"Idempotency-Key": key or uuid4().hex})


def test_create_rel_is_idempotent(catalog):
    payload, key = rel_payload(catalog), uuid4().hex
    first = post("/rels", payload, key)
    assert first.status_code == 201, first.text
    assert post("/rels", payload, key).json() == first.json()

    reused = post("/rels", rel_payload(catalog), key)
    assert reused.status_code == 409
    assert reused.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    with SessionLocal() as s:
        count = s.execute(text("SELECT COUNT(*) FROM rel WHERE rel_type_id = :r"), {"r": catalog["rel_type"]})
        assert count.scalar_one() == 1


def test_create_rel_rejects_wrong_ci_type(catalog):
    swapped = roles(catalog, cis=catalog["cis"][::-1])
    response = post("/rels", rel_payload(catalog, roles=swapped))
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "DOMAIN_CI_TYPE_MISMATCH"


def test_supersede_closes_old_rel_and_replays(catalog):
    old = rel_payload(catalog)
    assert post("/rels", old).status_code == 201
    payload = {"effective_date": "2026-06-01T00:00:00", "new_guid": str(uuid4()), "new_roles": roles(catalog)}
    key = uuid4().hex
    path = f"/rels/{old['guid']}/supersede"

    first = post(path, payload, key)
    assert first.status_code == 200, first.text
    assert post(path, payload, key).json() == first.json()

    with SessionLocal() as s:
        rows = s.execute(
            text("SELECT guid, thru_date FROM rel WHERE rel_type_id = :r"), {"r": catalog["rel_type"]}
        ).all()
    thru = {guid: thru_date for guid, thru_date in rows}
    assert thru.keys() == {old["guid"], payload["new_guid"]}
    assert str(thru[old["guid"]]) == "2026-06-01 00:00:00"
    assert thru[payload["new_guid"]] is None


def test_supersede_unknown_rel_is_404(catalog):
    payload = {"effective_date": "2026-06-01T00:00:00", "new_guid": str(uuid4()), "new_roles": roles(catalog)}
    assert post(f"/rels/{uuid4()}/supersede", payload).status_code == 404


def test_impact_follows_active_relations(catalog):
    assert post("/rels", rel_payload(catalog)).status_code == 201
    url = f"/api/v1/impact/cis/{catalog['cis'][1]}"

    active = client.get(url, params={"as_of": "2026-02-01T00:00:00"}).json()["impacts"]
    assert [i["functionality_code"] for i in active] == [f"F-{catalog['tag']}"]
    assert client.get(url, params={"as_of": "2025-01-01T00:00:00"}).json()["impacts"] == []
