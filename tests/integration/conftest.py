"""Integration tests: need MySQL 8.0 with db/migrations applied (see README)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app


class Api:
    def __init__(self) -> None:
        self.client = TestClient(app)

    def get(self, path, **params):
        return self.client.get(f"/api/v1{path}", params=params)

    def post(self, path, payload, key=None, idempotent=True):
        headers = {"Idempotency-Key": key or uuid4().hex} if idempotent else {}
        return self.client.post(f"/api/v1{path}", json=payload, headers=headers)

    def patch(self, path, payload):
        return self.client.patch(f"/api/v1{path}", json=payload)

    def create(self, path, payload) -> dict:
        response = self.post(path, payload)
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def tag():
    return uuid4().hex[:12]


@pytest.fixture
def catalog(api, tag):
    """A relation type with two typed slots, one CI for each, and a functionality on the first."""
    types = [api.create("/ci-types", {"code": f"T{i}-{tag}", "name": f"type {i}"})["id"] for i in (1, 2)]
    cis = [
        api.create("/cis", {"ci_type_id": t, "external_key": f"ci{t}-{tag}", "name": f"ci {t}"})["id"]
        for t in types
    ]
    rel_type = api.create(
        "/rel-types",
        {
            "code": f"R-{tag}",
            "name": "rel",
            "description": "rel",
            "roles": [
                {"role_slot": slot, "allowed_ci_type_id": t, "name": f"role {slot}", "description": "role"}
                for slot, t in enumerate(types, start=1)
            ],
        },
    )
    role_types = [r["id"] for r in sorted(rel_type["roles"], key=lambda r: r["role_slot"])]
    functionality = api.create(
        "/functionalities", {"code": f"F-{tag}", "name": "functionality", "anchor_ci_id": cis[0]}
    )
    return {
        "tag": tag,
        "ci_types": types,
        "cis": cis,
        "rel_type": rel_type["id"],
        "role_types": role_types,
        "functionality": functionality["id"],
    }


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


def supersede_payload(catalog, effective="2026-06-01T00:00:00", **overrides):
    return {"effective_date": effective, "new_guid": str(uuid4()), "new_roles": roles(catalog)} | overrides


def error_code(response):
    return response.json()["detail"]["code"]
