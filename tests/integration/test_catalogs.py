from .conftest import error_code


def test_ci_type_duplicate_code_is_409_and_list_is_sorted(api, tag):
    for code in (f"Z-{tag}", f"A-{tag}"):
        api.create("/ci-types", {"code": code, "name": code})
    duplicate = api.post("/ci-types", {"code": f"A-{tag}", "name": "again"})
    assert (duplicate.status_code, error_code(duplicate)) == (409, "DOMAIN_DUPLICATE_KEY")
    codes = [t["code"] for t in api.get("/ci-types").json()]
    assert codes == sorted(codes)
    assert {f"A-{tag}", f"Z-{tag}"} <= set(codes)


def test_ci_identity(api, tag, catalog):
    ci_type = catalog["ci_types"][0]
    ci = api.create("/cis", {"ci_type_id": ci_type, "external_key": f"k-{tag}", "name": "old"})
    assert api.get(f"/cis/{ci['id']}").json()["status"] == "PLANNED"

    updated = api.patch(f"/cis/{ci['id']}", {"name": "new", "status": "RETIRED"}).json()
    assert (updated["name"], updated["status"], updated["external_key"]) == ("new", "RETIRED", f"k-{tag}")
    assert api.patch(f"/cis/{ci['id']}", {"external_key": "other"}).status_code == 422

    assert api.get("/cis/999999999").status_code == 404
    unknown_type = api.post("/cis", {"ci_type_id": 999999999, "external_key": f"u-{tag}", "name": "x"})
    assert (unknown_type.status_code, error_code(unknown_type)) == (404, "DOMAIN_NOT_FOUND")
    repeated = api.post("/cis", {"ci_type_id": ci_type, "external_key": f"k-{tag}", "name": "x"})
    assert repeated.status_code == 409


def test_rel_type_requires_exactly_slots_1_and_2(api, tag, catalog):
    role = {"role_slot": 1, "allowed_ci_type_ids": [catalog["ci_types"][0]], "name": "r", "description": "r"}
    for slots in ((1,), (1, 1), (1, 2, 2), (2, 3)):
        payload = {"code": f"X-{tag}", "name": "x", "description": "x",
                   "roles": [role | {"role_slot": s} for s in slots]}
        response = api.post("/rel-types", payload)
        assert (response.status_code, error_code(response)) == (422, "DOMAIN_ARITY_VIOLATION"), slots


def test_rel_type_creation_is_atomic(api, tag, catalog):
    roles = [
        {"role_slot": 1, "allowed_ci_type_ids": [catalog["ci_types"][0]], "name": "r", "description": "r"},
        {"role_slot": 2, "allowed_ci_type_ids": [999999999], "name": "r", "description": "r"},
    ]
    response = api.post("/rel-types", {"code": f"A-{tag}", "name": "a", "description": "a", "roles": roles})
    assert response.status_code == 404
    assert f"A-{tag}" not in [t["code"] for t in api.get("/rel-types").json()]
