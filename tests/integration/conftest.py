"""Integration tests: need MySQL 8.0 with db/migrations applied (see README)."""
import json
import logging
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url

from app.main import app
from tests.fake_issuer import IDP

# The application account can neither delete nor create databases; some tests must.
OWNER = make_url(os.environ.get("MIGRATION_DATABASE_URL", "mysql+pymysql://unset@127.0.0.1:1/none"))


class Api:
    def __init__(self, token: str) -> None:
        self.client = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    def get(self, path, **params):
        return self.client.get(f"/api/v1{path}", params=params)

    def post(self, path, payload, key=None, idempotent=True, headers=None):
        headers = dict(headers or {})
        if idempotent:
            headers["Idempotency-Key"] = key or uuid4().hex
        return self.client.post(f"/api/v1{path}", json=payload, headers=headers)

    def patch(self, path, payload, headers=None):
        return self.client.patch(f"/api/v1{path}", json=payload, headers=headers)

    def create(self, path, payload) -> dict:
        response = self.post(path, payload)
        assert response.status_code == 201, response.text
        return response.json()


@pytest.fixture(scope="session")
def idp():
    return IDP


@pytest.fixture
def owner():
    engine = create_engine(OWNER, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        yield connection
    engine.dispose()


@pytest.fixture
def as_user(idp):
    """An API client for a subject with the given roles."""
    return lambda subject, *roles: Api(idp.token(subject, *roles))


@pytest.fixture
def admin(as_user):
    """Makes one client per call, for tests that use threads."""
    return lambda: as_user("test-admin", "cmdb-admin")


@pytest.fixture
def api(admin):
    return admin()


@pytest.fixture
def logs():
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(json.loads(record.getMessage()))

    handler = Collect()
    logger = logging.getLogger("cmdb")
    logger.addHandler(handler)
    yield records
    logger.removeHandler(handler)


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
                {"role_slot": slot, "allowed_ci_type_ids": [t], "name": f"role {slot}", "description": "role"}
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


@pytest.fixture
def ci(api, tag):
    """Creates CIs of one type: ci("name", environment=..., owner=True)."""
    type_code = f"CI-{tag}"
    type_id = api.create("/ci-types", {"code": type_code, "name": "type"})["id"]
    team = api.create("/parties", {"kind": "TEAM", "external_key": f"t-{tag}", "name": "team"})["id"]

    def create(name, active=False, **fields):
        payload = {"ci_type_id": type_id, "external_key": f"{name}-{tag}", "name": name} | fields
        ci_id = api.create("/cis", payload)["id"]
        if active:
            api.create(f"/cis/{ci_id}/responsibles", {"role": "OWNER", "party_id": team})
            assert api.patch(f"/cis/{ci_id}", {"status": "ACTIVE"}).status_code == 200
        return ci_id

    create.type_code, create.type_id, create.team = type_code, type_id, team
    return create


def refused(response):
    return response.status_code, error_code(response)
