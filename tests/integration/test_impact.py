from .conftest import rel_payload


def impact(api, ci_id, **params):
    return api.get(f"/impact/cis/{ci_id}", **params)


def functionality(api, catalog, name, ci):
    return api.create(
        "/functionalities", {"code": f"{name}-{catalog['tag']}", "name": name, "anchor_ci_id": ci}
    )["id"]


def test_only_relations_active_at_as_of_are_followed(api, catalog):
    api.create("/rels", rel_payload(catalog, thru_date="2026-03-01T00:00:00"))
    part = catalog["cis"][1]

    inside = impact(api, part, as_of="2026-02-01T00:00:00").json()
    assert inside["impacted_ci_ids"] == sorted(catalog["cis"])
    assert [i["functionality_id"] for i in inside["impacts"]] == [catalog["functionality"]]

    after = impact(api, part, as_of="2026-04-01T00:00:00").json()
    assert (after["impacted_ci_ids"], after["impacts"]) == ([part], [])
    # 2026-02-28 20:00 in UTC-5 is already March 1 01:00 UTC, past thru_date.
    assert impact(api, part, as_of="2026-02-28T20:00:00-05:00").json()["impacts"] == []


def test_max_depth_limits_the_walk(api, catalog):
    api.create("/rels", rel_payload(catalog))
    body = impact(api, catalog["cis"][1], max_depth=0).json()
    assert body["impacted_ci_ids"] == [catalog["cis"][1]]


def test_diamond_is_deduplicated_with_exact_traceability(api, catalog):
    top = catalog["functionality"]
    ci = catalog["cis"][0]
    left, right, bottom = (functionality(api, catalog, n, ci) for n in ("left", "right", "bottom"))
    for parent, child in ((top, left), (top, right), (left, bottom), (right, bottom)):
        api.create(f"/functionalities/{parent}/edges", {"child_functionality_id": child})
    story = api.create(
        "/user-stories",
        {"external_key": f"US-{catalog['tag']}", "title": "s", "functionality_id": bottom,
         "acceptance_criteria": [{"code": "1", "description": "a"}, {"code": "2", "description": "b"}]},
    )
    ac_ids = [a["id"] for a in story["acceptance_criteria"]]
    case = api.create(
        "/test-cases", {"code": f"TC-{catalog['tag']}", "title": "t", "functionality_id": bottom}
    )

    impacts = impact(api, ci).json()["impacts"]
    assert sorted(i["functionality_id"] for i in impacts) == sorted([top, left, right, bottom])
    found = next(i for i in impacts if i["functionality_id"] == bottom)
    assert found["user_story_ids"] == [story["id"]]
    assert found["acceptance_criteria_ids"] == ac_ids
    assert found["test_case_ids"] == [case["id"]]
    assert (found["user_stories_count"], found["acceptance_criteria_count"], found["test_cases_count"]) == (1, 2, 1)


def test_unknown_ci_and_bad_parameters(api, catalog):
    assert impact(api, 999999999).status_code == 404
    assert impact(api, catalog["cis"][0], as_of="nope").status_code == 422
    assert impact(api, catalog["cis"][0], max_depth=1000).status_code == 422
