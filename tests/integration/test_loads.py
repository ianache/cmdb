"""US-36 and US-37: loads from sources and what they do not overwrite."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from scripts import load_cis

from .conftest import refused
from .test_changes import NEEDS_REF, PROTECTED, REF, set_policy


@pytest.fixture
def source(api, tag):
    def create(name, **fields):
        return api.create("/sources", {"code": f"{name}-{tag}", "name": name} | fields)["code"]

    return create


@pytest.fixture
def load(api, ci):
    def send(source, *items, headers=None, client=None, **fields):
        items = [{"ci_type": ci.type_code, "name": item["source_key"]} | item for item in items]
        return (client or api).post(f"/sources/{source}/loads", {"items": items} | fields, headers=headers)

    return send


def summary(response):
    assert response.status_code == 200, response.text
    return {name: count for name, count in response.json()["summary"].items() if count}


def open_discrepancies(api, ci_id, **params):
    return api.get("/discrepancies", ci_id=ci_id, **params).json()["items"]


def test_loading_twice_does_not_repeat_cis(api, load, source, tag):
    scan = source("scan")
    items = [{"source_key": f"h{i}-{tag}", "name": f"host {i}", "environment": "TEST"} for i in range(3)]
    first = load(scan, *items)
    assert summary(first) == {"created": 3}
    assert summary(load(scan, *items)) == {"unchanged": 3}
    items[0]["name"] = "renamed"
    changed = load(scan, *items)
    assert summary(changed) == {"updated": 1, "unchanged": 2}
    ci_id = first.json()["items"][0]["ci_id"]
    found = api.get(f"/cis/{ci_id}").json()
    assert (found["name"], found["status"], found["external_key"]) == ("renamed", "PLANNED", f"h0-{tag}")
    known = api.get(f"/cis/{ci_id}/sources").json()
    assert [(k["source"], k["source_key"]) for k in known["known_by"]] == [(scan, f"h0-{tag}")]
    assert known["values_from"] == {"name": scan, "environment": scan}
    assert api.get(f"/cis/{ci_id}/history").json()["items"][0]["source"] == scan


def test_a_rehearsal_writes_nothing_and_tells_the_same(api, load, source, tag):
    scan = source("scan")
    items = [{"source_key": f"a-{tag}"}, {"source_key": f"b-{tag}", "ci_type": "nope"}]
    rehearsal = load(scan, *items, dry_run=True).json()
    assert (rehearsal["summary"]["created"], rehearsal["items"][0]["ci_id"]) == (1, None)
    assert rehearsal["rejected"] == [{"source_key": f"b-{tag}", "error": "there is no CI type nope"}]
    assert refused(load(scan, *items)) == (422, "DOMAIN_LOAD_REJECTED")
    assert api.get("/cis", q=tag).json()["items"] == []
    assert api.get("/audit-events", object_type="data_source").json()["items"][0]["action"] == "create"
    assert summary(load(scan, items[0])) == {"created": 1}


def test_a_load_links_the_ci_that_was_already_there(api, ci, load, source, tag):
    known, scan = ci("known"), source("scan")
    item = {"source_key": "serial-1", "external_key": f"KNOWN-{tag}", "name": "known"}
    assert load(scan, item).json()["items"][0]["ci_id"] == known
    assert load(scan, {"source_key": "serial-1", "name": "known"}).json()["items"][0]["ci_id"] == known
    both = load(scan, item, {"source_key": "serial-2", "external_key": f"known-{tag}-", "name": "x"}, dry_run=True)
    assert both.json()["rejected"] == []
    api.create("/ci-types", {"code": f"X-{tag}", "name": "x"})
    assert "another type" in load(scan, item | {"ci_type": f"X-{tag}"}, dry_run=True).json()["rejected"][0]["error"]


def test_bad_loads(api, load, source, tag):
    scan = source("scan")
    twice = load(scan, {"source_key": "a", "external_key": f"k-{tag}"}, {"source_key": "b", "external_key": f"K-{tag}"})
    assert twice.status_code == 422
    assert load(scan).status_code == 422
    assert load(scan, {"source_key": "a", "environment": "MARS"}).status_code == 422
    assert refused(load("MANUAL", {"source_key": "a"})) == (422, "DOMAIN_LOAD_REJECTED")
    assert refused(load("nope", {"source_key": "a"})) == (404, "DOMAIN_NOT_FOUND")


def test_a_conflict_leaves_a_discrepancy_and_the_better_value(api, load, source, tag):
    good = source("good", priority=10)
    poor = source("poor", priority=50, attribute_priorities={"environment": 5})
    key = {"source_key": f"h-{tag}", "name": "h"}
    ci_id = load(good, key | {"criticality": "HIGH", "environment": "TEST"}).json()["items"][0]["ci_id"]

    second = load(poor, key | {"criticality": "LOW", "environment": "STAGING"})
    assert summary(second) == {"updated": 1, "conflicts": 1}
    found = api.get(f"/cis/{ci_id}").json()
    assert (found["criticality"], found["environment"]) == ("HIGH", "STAGING")
    [case] = open_discrepancies(api, ci_id)
    assert (case["attribute"], case["recorded_value"], case["found_value"], case["source"]) == (
        "criticality", "HIGH", "LOW", poor,
    )
    assert summary(load(poor, key | {"criticality": "MEDIUM", "environment": "STAGING"})) == {
        "unchanged": 1, "conflicts": 1,
    }
    assert [d["found_value"] for d in open_discrepancies(api, ci_id)] == ["MEDIUM"]
    load(poor, key | {"criticality": "HIGH"})  # now it agrees
    assert open_discrepancies(api, ci_id) == []
    [closed] = open_discrepancies(api, ci_id, open=False)
    assert closed["resolution"] == "MATCHED"


def test_missing_values_erase_nothing(api, load, source, tag):
    scan = source("scan")
    key = {"source_key": f"h-{tag}"}
    ci_id = load(scan, key | {"description": "text"}).json()["items"][0]["ci_id"]
    assert summary(load(scan, key)) == summary(load(scan, key | {"description": ""})) == {"unchanged": 1}
    assert api.get(f"/cis/{ci_id}").json()["description"] == "text"


def test_what_people_write_counts_as_a_source(api, ci, load, source, tag):
    by_hand = ci("hand", criticality="HIGH")
    scan, best = source("scan"), source("best", priority=1)
    item = {"source_key": f"hand-{tag}", "name": "hand", "criticality": "LOW"}
    assert summary(load(scan, item)) == {"unchanged": 1, "conflicts": 1}  # a tie keeps what is there
    assert summary(load(best, item)) == {"updated": 1}
    assert open_discrepancies(api, by_hand) == []  # the first source was right after all
    api.patch(f"/cis/{by_hand}", {"criticality": "MEDIUM"})
    assert api.get(f"/cis/{by_hand}/sources").json()["values_from"] == {"criticality": "MANUAL"}
    assert summary(load(scan, item)) == {"unchanged": 1, "conflicts": 1}


def test_a_decision_is_not_asked_again(api, ci, load, source, tag):
    by_hand, scan = ci("hand", criticality="HIGH"), source("scan")
    item = {"source_key": f"hand-{tag}", "name": "hand", "criticality": "LOW"}
    load(scan, item)
    [case] = open_discrepancies(api, by_hand)
    url = f"/discrepancies/{case['id']}/resolve"
    assert api.post(url, {"resolution": "KEEP"}).status_code == 422  # it needs a note
    kept = api.post(url, {"resolution": "KEEP", "note": "checked"}).json()
    assert (kept["resolution"], kept["resolved_by"]) == ("KEEP", "test-admin")
    assert refused(api.post(url, {"resolution": "KEEP", "note": "again"})) == (409, "DOMAIN_ALREADY_RESOLVED")
    load(scan, item)
    assert open_discrepancies(api, by_hand) == []
    load(scan, item | {"criticality": "MEDIUM"})
    [case] = open_discrepancies(api, by_hand)
    api.post(f"/discrepancies/{case['id']}/resolve", {"resolution": "ACCEPT", "note": "right"})
    assert api.get(f"/cis/{by_hand}").json()["criticality"] == "MEDIUM"
    assert api.get(f"/cis/{by_hand}/sources").json()["values_from"]["criticality"] == scan


def test_loads_and_resolutions_need_the_change_reference(api, ci, load, source, tag):
    protected, scan = ci("prod", **PROTECTED), source("scan", priority=1)
    poor = source("poor", priority=900)
    item = {"source_key": f"prod-{tag}", "name": "renamed"}
    load(poor, item)
    [case] = open_discrepancies(api, protected)
    accept = {"resolution": "ACCEPT", "note": "right"}
    set_policy(api, True)
    try:
        assert refused(load(scan, item)) == refused(load(scan, item, dry_run=True)) == NEEDS_REF
        assert refused(api.post(f"/discrepancies/{case['id']}/resolve", accept)) == NEEDS_REF
        assert open_discrepancies(api, protected)
        assert summary(load(scan, item, headers=REF)) == {"updated": 1}
    finally:
        set_policy(api, False)


def test_simultaneous_loads_do_not_repeat_cis(admin, api, load, source, tag):
    scan = source("scan")
    items = [{"source_key": f"h{i}-{tag}"} for i in range(20)]
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda n: load(scan, *items[:: 1 if n % 2 else -1], client=admin()), range(6)))
    assert {a.status_code for a in answers} <= {200, 409, 503}
    assert summary(load(scan, *items)).get("created") is None
    assert len(api.get("/cis", q=tag, limit=200).json()["items"]) == 20


def test_a_csv_file(api, ci, source, tag, tmp_path, capsys):
    scan, path = source("scan"), tmp_path / "cis.csv"
    path.write_text(f"source_key,ci_type,name,environment\n"
                    f"a-{tag},{ci.type_code},Café,TEST\nb-{tag},{ci.type_code},b,\n",
                    encoding="utf-8-sig")
    items = load_cis.read(path)
    assert load_cis.load(api.client, scan, items, dry_run=True)
    assert api.get("/cis", q=tag).json()["items"] == []
    assert load_cis.load(api.client, scan, items, dry_run=False)
    assert "2 created" in capsys.readouterr().out
    assert [c["name"] for c in api.get("/cis", q=tag).json()["items"]] == ["Café", "b"]
    assert not load_cis.load(api.client, scan, [{"source_key": "x", "colour": "red"}], dry_run=False)
    assert "items.0.colour" in capsys.readouterr().err
    path.write_text("source_key,name\na\n")
    with pytest.raises(ValueError, match="line 2"):
        load_cis.read(path)


def test_a_source_can_change_its_key_for_a_ci(api, ci, load, source, tag):
    known, scan = ci("known"), source("scan")
    item = {"source_key": "old", "external_key": f"known-{tag}", "name": "known"}
    load(scan, item)
    assert load(scan, item | {"source_key": "new"}).json()["items"][0]["ci_id"] == known
    assert [k["source_key"] for k in api.get(f"/cis/{known}/sources").json()["known_by"]] == ["new"]
    two = load(scan, {"source_key": "new", "name": "known"}, item | {"source_key": "newer"}, dry_run=True).json()
    assert "also new" in two["rejected"][0]["error"]


def test_keys_the_database_takes_for_the_same(api, load, source, tag):
    """It ignores accents, so they cannot be two CIs."""
    scan = source("scan")
    load(scan, {"source_key": f"ñ-{tag}"})
    found = load(scan, {"source_key": f"n-{tag}"}, {"source_key": f"é-{tag}"}, {"source_key": f"e-{tag}"}, dry_run=True)
    rejected = {r["source_key"]: r["error"] for r in found.json()["rejected"]}
    assert rejected.keys() == {f"n-{tag}", f"e-{tag}"}
    assert f"ñ-{tag}" in rejected[f"n-{tag}"] and f"é-{tag}" in rejected[f"e-{tag}"]


def test_a_decision_holds_after_a_correction_by_hand(api, ci, load, source, tag):
    by_hand, scan = ci("hand", environment="PRODUCTION"), source("scan")
    item = {"source_key": f"hand-{tag}", "name": "hand", "environment": "TEST"}
    load(scan, item)
    api.patch(f"/cis/{by_hand}", {"environment": "STAGING"})
    [case] = open_discrepancies(api, by_hand)
    assert case["recorded_value"] == "STAGING"
    api.post(f"/discrepancies/{case['id']}/resolve", {"resolution": "KEEP", "note": "checked"})
    load(scan, item)
    assert open_discrepancies(api, by_hand) == []


def test_what_a_source_said_before_does_not_stay_open(api, ci, load, source, tag):
    by_hand, scan = ci("hand", environment="PRODUCTION"), source("scan")
    item = {"source_key": f"hand-{tag}", "name": "hand"}
    load(scan, item | {"environment": "TEST"})
    api.patch(f"/sources/{scan}", {"priority": 1})
    assert summary(load(scan, item | {"environment": "STAGING"})) == {"updated": 1}
    assert open_discrepancies(api, by_hand) == []


def test_simultaneous_loads_of_a_new_key_make_one_ci(admin, api, load, source, tag):
    scan = source("scan")

    def send(n):
        return load(scan, {"source_key": "same", "external_key": f"k{n}-{tag}", "name": "x"}, client=admin())

    with ThreadPoolExecutor(4) as pool:
        assert {r.status_code for r in pool.map(send, range(4))} == {200}
    assert len(api.get("/cis", q=tag).json()["items"]) == 1


def test_loads_and_edits_do_not_block_each_other(admin, api, ci, load, source, tag):
    cis = [ci(f"c{i}") for i in range(12)]
    sources = [source("one"), source("two", priority=50)]
    items = [{"source_key": f"c{i}-{tag}", "name": f"c{i}", "environment": "TEST"} for i in range(12)]

    def work(n):
        client = admin()
        if n % 3 == 2:
            return client.post("/baselines", {"code": f"{n}-{tag}", "name": "b", "ci_ids": cis[::-1]})
        values = {"environment": ("TEST", "STAGING")[n % 4 // 2]}
        return load(sources[n % 2], *[i | values for i in items[:: 1 if n % 4 else -1]], client=client)

    with ThreadPoolExecutor(6) as pool:
        assert {r.status_code for r in pool.map(work, range(36))} <= {200, 201}


def test_files_from_a_spreadsheet(tmp_path, capsys):
    path = tmp_path / "cis.csv"
    path.write_bytes("source_key;ci_type;name\na;T;Camión, rojo\n".encode("cp1252"))
    assert load_cis.read(path) == [{"source_key": "a", "ci_type": "T", "name": "Camión, rojo"}]
    assert "Windows-1252" in capsys.readouterr().err
    for content, message in (
        ("source_key,name,name\na,b,c\n", "twice"), ("source_key,name\na,b\na,c\n", "a is in lines 2 and 3"),
    ):
        path.write_text(content)
        with pytest.raises(ValueError, match=message):
            load_cis.read(path)


def test_the_script_fails_if_the_load_would(api, ci, source, tag, capsys):
    scan = source("scan")
    assert not load_cis.load(api.client, scan, [{"source_key": tag, "name": "x", "ci_type": "nope"}], dry_run=True)
    assert not load_cis.load(api.client, "A/B", [{"source_key": tag, "name": "x", "ci_type": "nope"}], dry_run=True)
    assert "Traceback" not in capsys.readouterr().err
