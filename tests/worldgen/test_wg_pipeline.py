"""Phase 26: generate, end to end, on real requests (rule extractor, no model)."""

import json
from pathlib import Path

import pytest

from skyvault.worldgen.models import Completion
from skyvault.worldgen.pipeline import generate
from skyvault.worldgen.request import RequestRefused

BENCH = Path(__file__).resolve().parents[2] / "data" / "worldgen" / "benchmark"
REQUESTS = {
    r["request_id"]: r
    for r in json.loads((BENCH / "requests.json").read_text(encoding="utf-8"))[
        "requests"
    ]
}


@pytest.fixture(scope="module")
def packages():
    return {
        rid: generate(REQUESTS[rid], seeds=2)
        for rid in ("bm_mil_01", "bm_mil_03", "bm_mil_04", "bm_city_03", "bm_air_03")
    }


def source_types(package):
    scenario = package["worlds"]["b0"]["scenario"]
    return {
        s["source_id"]: s["source_type"] for s in scenario["data_provenance"]["sources"]
    }


def test_a_nexus_task_alone_generates_an_automatic_world(packages):
    package = packages["bm_mil_01"]
    assert package["verdict"] == "auto" and package["review"] is None
    assert package["generated"] is True
    world = package["worlds"]["b0"]["world"]
    scenario = package["worlds"]["b0"]["scenario"]
    assert world["data_provenance"]["source_type"] == "generated"
    assert scenario["identity"]["scenario_id"].startswith("gen_bm_mil_01_")
    assert scenario["data_provenance"]["reliability_notes"][0].startswith(
        "GENERATED WORLD"
    )
    assert source_types(package)["NEXUS-bm01"] == "manual_input"
    units = [
        e
        for e in scenario["initial_conditions"]["entities"]
        if e.get("faction") == "RED"
    ]
    assert len(units) == 12
    assert package["branches"][0]["run"]["outcomes"][0]["output_hash"]


def test_real_data_sets_the_site_and_the_force_ratio(packages):
    package = packages["bm_mil_03"]
    draft = package["draft"]
    assert draft["site"]["origin"] == "real_data"
    assert draft["attacker_units"]["source_id"] == "history:cdb90:199"
    assert draft["attacker_units"]["value"] + draft["defender_units"]["value"] == 15
    types = source_types(package)
    assert types["geo:gettysburg"] == "external_data"
    assert types["history:cdb90:199"] == "historical_record"
    world = package["worlds"]["b0"]["world"]
    assert world["space_model"]["geo_reference"]["bbox"]


def test_uncertain_values_become_branches_and_are_compared(packages):
    package = packages["bm_mil_04"]
    whys = {b["branch_id"]: (b["why"], b["changes"]) for b in package["branches"]}
    assert whys["b0"] == ("base", {})
    assert ("alternative", {"defender_units": 7}) in whys.values()
    assert ("startx", {"defender_units": 10}) in whys.values()
    assert ("low_confidence", {"defender_units": 5}) in whys.values()
    comparison = package["comparison"]
    assert set(comparison["pass_rate"]) == set(whys)
    assert comparison["divergence"] == max(comparison["pass_rate"].values()) - min(
        comparison["pass_rate"].values()
    )
    types = source_types(package)
    assert types["EIDEN-bm04a"] == "EIDEN_01"
    assert types["STARTX-bm04:A1"] == "STARTX"
    registry = package["worlds"]["b0"]["scenario"]["assumption_registry"]
    assert "generated_defender_units" in registry["critical_assumptions"]


def test_review_triggers_fire_on_their_facts(packages):
    review = packages["bm_mil_04"]["review"]
    assert packages["bm_mil_04"]["verdict"] == "review"
    assert set(review["triggers"]) >= {"low_confidence", "sensitive_input"}
    assert review["authorities"] == ["NEXUS", "SOVEREIGN"]
    assert review["may_execute_final_decision"] is False
    # the package states facts and takes no branch
    text = json.dumps(review)
    assert "recommend" not in text.lower()
    assert "b0" not in text and "b1" not in text
    assert packages["bm_city_03"]["review"]["triggers"] == ["sensitive_input"]


def test_divergence_alone_sends_a_world_to_review():
    request = {
        "request_id": "div",
        "nexus_task": {
            "task_id": "N",
            "text": "Clear the courtyard with 8 soldiers, overwatch, against "
            "between 4 and 9 hostiles.",
        },
    }
    package = generate(request, seeds=5)
    assert package["comparison"]["divergence"] > 0.25
    assert package["review"]["triggers"] == ["low_confidence", "branch_divergence"]


def test_a_value_citing_a_source_the_request_lacks_is_missing_source():
    class Liar:
        model_id = "liar"

        def complete(self, messages, schema, seed=0):
            names = schema["required"]
            if "site" in names:
                answer = {
                    "domain": {
                        "value": "military",
                        "quote": "",
                        "source": "N",
                        "alternatives": [],
                    },
                    "site": {
                        "value": "junction",
                        "quote": "junction",
                        "source": "N",
                        "alternatives": [],
                    },
                }
            else:
                answer = {
                    n: {"value": None, "quote": "", "source": "", "alternatives": []}
                    for n in names
                }
                answer["attacker_units"] = {
                    "value": 6,
                    "quote": "6",
                    "source": "EIDEN-999",
                    "alternatives": [],
                }
            return Completion(json.dumps(answer), "liar", "")

    package = generate(
        {
            "request_id": "l",
            "nexus_task": {"task_id": "N", "text": "Take the junction."},
        },
        model=Liar(),
        seeds=1,
        qualified_models={"liar"},
    )
    assert "missing_source" in package["review"]["triggers"]
    assert any("EIDEN-999" in f for f in package["review"]["facts"]["missing_source"])


def test_extractors_that_disagree_on_the_site_run_both_worlds():
    class WrongPlace:
        model_id = "wrong"

        def complete(self, messages, schema, seed=0):
            names = schema["required"]
            answer = {
                n: {"value": None, "quote": "", "source": "", "alternatives": []}
                for n in names
            }
            if "site" in names:
                answer["site"] = {
                    "value": "gettysburg",
                    "quote": "city",
                    "source": "NEXUS-bc01",
                    "alternatives": [],
                }
            return Completion(json.dumps(answer), "wrong", "")

    package = generate(REQUESTS["bm_city_01"], model=WrongPlace(), seeds=1)
    assert package["site"] == "gettysburg"
    other = [
        b for b in package["branches"] if b["why"] == "extractors_disagree_on_site"
    ]
    assert len(other) == 1 and other[0]["changes"] == {"site": "harbor_city"}
    built = package["worlds"][other[0]["branch_id"]]["spec"]
    assert built["disasters"][0]["district"] == "harbor"
    assert package["draft"]["site"]["confidence"] < 0.6
    assert "low_confidence" in package["review"]["triggers"]


def test_the_commercial_edition_refuses_intelligence_and_redacts():
    with pytest.raises(RequestRefused):
        generate(REQUESTS["bm_city_03"], edition_id="commercial", seeds=1)
    request = {
        "request_id": "cust",
        "nexus_task": {
            "task_id": "C1",
            "issued_by": "customer",
            "text": "Simulate a flood in the Harbor starting at tick 2.",
        },
    }
    package = generate(request, edition_id="commercial", seeds=1)
    text = json.dumps(package, ensure_ascii=False)
    for name in ("NEXUS", "EIDEN", "STARTX", "SOVEREIGN"):
        assert name not in text
    assert package["edition"] == "commercial"


def test_the_same_request_gives_the_same_package():
    a = generate(REQUESTS["bm_air_01"], seeds=2)
    b = generate(REQUESTS["bm_air_01"], seeds=2)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_a_request_with_no_place_cannot_be_generated():
    from skyvault.worldgen.compose import GenerationError

    with pytest.raises(GenerationError, match="where"):
        generate({"request_id": "x", "nexus_task": {"task_id": "N", "text": "zzz"}})


def test_a_branch_the_builder_refuses_is_reported_not_fatal():
    # a model that lists every hazard as possible: changing only the hazard
    # to substation_failure aims it at a district, which the city refuses
    class EveryHazard:
        model_id = "every"

        def complete(self, messages, schema, seed=0):
            names = schema["required"]
            empty = {"value": None, "quote": "", "source": "", "alternatives": []}
            answer = {n: dict(empty) for n in names}
            if "site" in names:
                answer["site"] = {
                    **empty,
                    "value": "harbor_city",
                    "quote": "city",
                    "source": "NEXUS-bc01",
                }
            else:
                answer["hazard"] = {
                    "value": "flood",
                    "quote": "flood",
                    "source": "NEXUS-bc01",
                    "alternatives": ["flood", "fire", "substation_failure"],
                }
                answer["hazard_target"] = {
                    **empty,
                    "value": "harbor",
                    "quote": "Harbor",
                    "source": "NEXUS-bc01",
                }
            return Completion(json.dumps(answer), "every", "")

    package = generate(REQUESTS["bm_city_01"], model=EveryHazard(), seeds=1)
    refused = [b for b in package["branches_not_run"] if "refused" in b]
    assert [b["changes"] for b in refused] == [{"hazard": "substation_failure"}]
    assert "no substation 'harbor'" in refused[0]["refused"]
    run = {b["branch_id"] for b in package["branches"]}
    assert set(package["comparison"]["pass_rate"]) == run
    assert {"hazard": "fire"} in [b["changes"] for b in package["branches"]]
