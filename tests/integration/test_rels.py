from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from .conftest import error_code, rel_payload, roles, supersede_payload


def rels(api, catalog, **params):
    return api.get("/rels", rel_type_id=catalog["rel_type"], **params).json()


def test_create_rel_is_idempotent(api, catalog):
    payload, key = rel_payload(catalog), uuid4().hex
    first = api.post("/rels", payload, key)
    assert first.status_code == 201, first.text
    assert api.post("/rels", payload, key).json() == first.json()

    reused = api.post("/rels", rel_payload(catalog), key)
    assert (reused.status_code, error_code(reused)) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert len(rels(api, catalog)) == 1


def test_create_rel_requires_idempotency_key(api, catalog):
    assert api.post("/rels", rel_payload(catalog), idempotent=False).status_code == 422


def test_create_rel_validates_dates_types_and_arity(api, catalog):
    cases = [
        (rel_payload(catalog, thru_date="2025-01-01T00:00:00"), 409, "DOMAIN_TEMPORAL_OVERLAP"),
        (rel_payload(catalog, roles=roles(catalog, catalog["cis"][::-1])), 409, "DOMAIN_CI_TYPE_MISMATCH"),
        (rel_payload(catalog, roles=roles(catalog)[:1]), 422, "DOMAIN_ARITY_VIOLATION"),
        (rel_payload(catalog, roles=roles(catalog, [999999999, catalog["cis"][1]])), 404, "DOMAIN_NOT_FOUND"),
    ]
    for payload, status, code in cases:
        response = api.post("/rels", payload)
        assert (response.status_code, error_code(response)) == (status, code), response.text
    assert rels(api, catalog) == []


def test_create_rel_rejects_overlap_but_allows_disjoint_periods(api, catalog):
    api.create("/rels", rel_payload(catalog, thru_date="2026-03-01T00:00:00"))
    overlap = api.post("/rels", rel_payload(catalog, from_date="2026-02-01T00:00:00"))
    assert (overlap.status_code, error_code(overlap)) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    api.create("/rels", rel_payload(catalog, from_date="2026-03-01T00:00:00"))


def test_concurrent_creates_leave_one_active_rel(admin, catalog):
    payloads = [rel_payload(catalog) for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(lambda p: admin().post("/rels", p).status_code, payloads))
    assert codes == [201] + [409] * 7


def test_close_rel(api, catalog):
    guid = api.create("/rels", rel_payload(catalog))["guid"]
    early = api.post(f"/rels/{guid}/close", {"thru_date": "2025-01-01T00:00:00"})
    assert (early.status_code, error_code(early)) == (409, "DOMAIN_TEMPORAL_OVERLAP")
    assert api.post(f"/rels/{uuid4()}/close", {"thru_date": "2026-02-01T00:00:00"}).status_code == 404

    closed = api.post(f"/rels/{guid}/close", {"thru_date": "2026-02-01T00:00:00"})
    assert closed.status_code == 200, closed.text
    assert [r["thru_date"] for r in rels(api, catalog, as_of="2026-01-15T00:00:00")] == ["2026-02-01T00:00:00"]
    assert api.post(f"/rels/{guid}/close", {"thru_date": "2026-05-01T00:00:00"}).status_code == 409


def test_query_rels_by_ci_and_date(api, catalog):
    guid = api.create("/rels", rel_payload(catalog))["guid"]
    found = api.get("/rels", ci_id=catalog["cis"][1], as_of="2026-02-01T00:00:00").json()
    assert [r["guid"] for r in found] == [guid]
    assert [r["ci_id"] for r in found[0]["roles"]] == catalog["cis"]
    assert api.get("/rels", ci_id=catalog["cis"][1], as_of="2025-01-01T00:00:00").json() == []
    assert [r["guid"] for r in api.get("/rels", ci_id=catalog["cis"][0]).json()] == [guid]


def test_timezone_offsets_are_converted_to_utc(api, catalog):
    api.create("/rels", rel_payload(catalog, from_date="2026-01-01T00:00:00-05:00"))
    assert rels(api, catalog)[0]["from_date"] == "2026-01-01T05:00:00"


def test_supersede_closes_old_rel_and_replays(api, catalog):
    old = api.create("/rels", rel_payload(catalog))["guid"]
    payload, key = supersede_payload(catalog), uuid4().hex
    first = api.post(f"/rels/{old}/supersede", payload, key)
    assert first.status_code == 200, first.text
    assert api.post(f"/rels/{old}/supersede", payload, key).json() == first.json()

    thru = {r["guid"]: r["thru_date"] for r in rels(api, catalog, as_of="2026-01-15T00:00:00")}
    assert thru == {old: "2026-06-01T00:00:00"}
    assert [r["guid"] for r in rels(api, catalog, as_of="2026-07-01T00:00:00")] == [payload["new_guid"]]


def test_supersede_errors_roll_back(api, catalog):
    assert api.post(f"/rels/{uuid4()}/supersede", supersede_payload(catalog)).status_code == 404
    old = api.create("/rels", rel_payload(catalog))["guid"]
    for payload in (
        supersede_payload(catalog, effective="2025-01-01T00:00:00"),
        supersede_payload(catalog, new_guid=old),
    ):
        assert api.post(f"/rels/{old}/supersede", payload).status_code == 409
    assert [r["thru_date"] for r in rels(api, catalog)] == [None]


def test_concurrent_supersede_has_a_single_winner(admin, api, catalog):
    old = api.create("/rels", rel_payload(catalog))["guid"]
    payloads = [supersede_payload(catalog, effective=f"2026-0{m}-01T00:00:00") for m in (6, 7)]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda p: admin().post(f"/rels/{old}/supersede", p).status_code, payloads))
    assert codes == [200, 409]
    assert len(rels(api, catalog, as_of="2026-12-01T00:00:00")) == 1
