"""Who can call each route (US-19, US-20)."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import error_code

READ, WRITE, CATALOG, AUDIT = "read", "write", "catalog", "audit"
GRANTS = {
    "cmdb-reader": {READ},
    "cmdb-editor": {READ, WRITE},
    "cmdb-admin": {READ, WRITE, CATALOG, AUDIT},
    "cmdb-auditor": {READ, AUDIT},
}
# A new route must be added here on purpose.
ROUTES = {
    ("GET", "/api/v1/ci-types"): READ,
    ("POST", "/api/v1/ci-types"): CATALOG,
    ("GET", "/api/v1/rel-types"): READ,
    ("POST", "/api/v1/rel-types"): CATALOG,
    ("POST", "/api/v1/cis"): WRITE,
    ("GET", "/api/v1/cis/{ci_id}"): READ,
    ("PATCH", "/api/v1/cis/{ci_id}"): WRITE,
    ("GET", "/api/v1/cis"): READ,
    ("GET", "/api/v1/cis/{ci_id}/history"): READ,
    ("GET", "/api/v1/cis/{ci_id}/responsibles"): READ,
    ("POST", "/api/v1/cis/{ci_id}/responsibles"): WRITE,
    ("POST", "/api/v1/cis/{ci_id}/responsibles/{role}/close"): WRITE,
    ("GET", "/api/v1/parties"): READ,
    ("POST", "/api/v1/parties"): CATALOG,
    ("PATCH", "/api/v1/parties/{party_id}"): CATALOG,
    ("PATCH", "/api/v1/rel-types/{rel_type_id}"): CATALOG,
    ("GET", "/api/v1/service-catalog"): READ,
    ("GET", "/api/v1/offerings"): READ,
    ("POST", "/api/v1/offerings"): WRITE,
    ("PATCH", "/api/v1/offerings/{offering_id}"): WRITE,
    ("GET", "/api/v1/rels"): READ,
    ("POST", "/api/v1/rels"): WRITE,
    ("POST", "/api/v1/rels/{rel_guid}/close"): WRITE,
    ("POST", "/api/v1/rels/{rel_guid}/supersede"): WRITE,
    ("POST", "/api/v1/functionalities"): WRITE,
    ("POST", "/api/v1/functionalities/{functionality_id}/edges"): WRITE,
    ("GET", "/api/v1/functionalities/{functionality_id}/ancestors"): READ,
    ("GET", "/api/v1/functionalities/{functionality_id}/descendants"): READ,
    ("GET", "/api/v1/functionalities/{functionality_id}/test-cases"): READ,
    ("GET", "/api/v1/epics"): READ,
    ("POST", "/api/v1/epics"): WRITE,
    ("POST", "/api/v1/user-stories"): WRITE,
    ("GET", "/api/v1/user-stories/{user_story_id}"): READ,
    ("POST", "/api/v1/user-stories/{user_story_id}/acs"): WRITE,
    ("POST", "/api/v1/test-cases"): WRITE,
    ("GET", "/api/v1/impact/cis/{ci_id}"): READ,
    ("GET", "/api/v1/audit-events"): AUDIT,
    ("PATCH", "/api/v1/functionalities/{functionality_id}"): WRITE,
    ("POST", "/api/v1/functionalities/{functionality_id}/edges/{child_id}/close"): WRITE,
    ("GET", "/api/v1/change-policy"): READ,
    ("PATCH", "/api/v1/change-policy"): CATALOG,
    ("GET", "/api/v1/emergency-changes"): READ,
    ("POST", "/api/v1/emergency-changes/{emergency_id}/regularize"): WRITE,
    ("GET", "/api/v1/sources"): READ,
    ("POST", "/api/v1/sources"): CATALOG,
    ("PATCH", "/api/v1/sources/{code}"): CATALOG,
    ("POST", "/api/v1/sources/{code}/loads"): WRITE,
    ("GET", "/api/v1/cis/{ci_id}/sources"): READ,
    ("GET", "/api/v1/verification-policy"): READ,
    ("PATCH", "/api/v1/verification-policy"): CATALOG,
    ("GET", "/api/v1/cis/{ci_id}/verifications"): READ,
    ("POST", "/api/v1/cis/{ci_id}/verifications"): WRITE,
    ("GET", "/api/v1/discrepancies"): READ,
    ("POST", "/api/v1/discrepancies/{discrepancy_id}/resolve"): WRITE,
    ("GET", "/api/v1/baselines"): READ,
    ("POST", "/api/v1/baselines"): WRITE,
    ("GET", "/api/v1/baselines/{baseline_id}"): READ,
    ("GET", "/api/v1/baselines/{baseline_id}/comparison"): READ,
    ("GET", "/api/v1/agreements"): READ,
    ("POST", "/api/v1/agreements"): WRITE,
    ("GET", "/api/v1/agreements/{agreement_id}"): READ,
    ("PATCH", "/api/v1/agreements/{agreement_id}"): WRITE,
    ("POST", "/api/v1/agreements/{agreement_id}/cis"): WRITE,
    ("POST", "/api/v1/agreements/{agreement_id}/cis/{ci_id}/close"): WRITE,
    ("GET", "/api/v1/cis/{ci_id}/information"): READ,
    ("GET", "/api/v1/findings"): READ,
    ("POST", "/api/v1/sources/{code}/findings"): WRITE,
    ("GET", "/api/v1/indicators"): READ,
}


def url(path):
    guid = "00000000-0000-4000-8000-00000000dead"
    for name in ("ci_id", "functionality_id", "user_story_id", "party_id", "rel_type_id", "offering_id",
                 "child_id", "emergency_id", "discrepancy_id", "baseline_id", "agreement_id", "code"):
        path = path.replace(f"{{{name}}}", "999999999")
    return path.replace("{rel_guid}", guid).replace("{role}", "OWNER")


def test_every_route_has_a_declared_permission():
    paths = app.openapi()["paths"]
    assert {(m.upper(), p) for p, methods in paths.items() for m in methods} == set(ROUTES)


@pytest.mark.parametrize("method, path", ROUTES)
def test_no_token_is_401(method, path):
    response = TestClient(app).request(method, url(path), json={})
    assert (response.status_code, error_code(response)) == (401, "UNAUTHENTICATED")
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["X-Request-ID"]


@pytest.mark.parametrize("role", GRANTS)
@pytest.mark.parametrize("route", ROUTES)
def test_permission_by_role(as_user, route, role):
    method, path = route
    response = as_user("u", role).client.request(method, url(path), json={})
    if ROUTES[route] in GRANTS[role]:
        assert response.status_code in (200, 404, 422)
    else:
        assert (response.status_code, error_code(response)) == (403, "FORBIDDEN")


def test_valid_token_without_roles_reads_nothing(as_user):
    assert as_user("u").get("/ci-types").status_code == 403


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer ", "Basic YTpi", "Bearer a b", "Bearer \xe9"])
def test_malformed_authorization_is_401(header):
    response = TestClient(app).get("/api/v1/ci-types", headers={"Authorization": header.encode("latin-1")})
    assert response.status_code == 401


def test_bearer_scheme_is_case_insensitive(idp):
    token = idp.token("u", "cmdb-reader")
    assert TestClient(app).get("/api/v1/ci-types", headers={"Authorization": f"bearer {token}"}).status_code == 200


def test_unknown_paths_do_not_reveal_themselves():
    assert TestClient(app).get("/api/v1/nope").status_code == 401


def test_overlong_reason_is_422(api, catalog):
    reason = ("é" * 501).encode()
    response = api.patch(f"/cis/{catalog['cis'][0]}", {"name": "n"}, headers={"X-Change-Reason": reason})
    assert response.status_code == 422
    accepted = api.patch(f"/cis/{catalog['cis'][0]}", {"name": "n"}, headers={"X-Change-Reason": ("é" * 500).encode()})
    assert accepted.status_code == 200
