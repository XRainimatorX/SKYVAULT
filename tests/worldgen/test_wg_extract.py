"""Phase 26: the rule extractor and the model extractor, on worked inputs."""

import json

from skyvault.worldgen.extract import LLMExtractor, RuleExtractor, number
from skyvault.worldgen.models import Completion
from skyvault.worldgen.request import validate_request


def request(text, intel=None):
    data = {"request_id": "t", "nexus_task": {"task_id": "N1", "text": text}}
    if intel:
        data["intel"] = [
            {"doc_id": "EIDEN-1", "text": intel, "reliability": "C", "credibility": "3"}
        ]
    return validate_request(data)


def values(draft):
    return {name: item["value"] for name, item in draft.items()}


def test_numbers_in_two_languages():
    assert [number(x) for x in ("7", "three", "Twelve", "兩", "十")] == [
        7,
        3,
        12,
        2,
        10,
    ]


def test_military_in_english():
    draft, asked = RuleExtractor().extract(
        request(
            "Seize the bridge with a platoon of 10 against a squad of 4 "
            "in a delaying action, within 18 turns. Our doctrine is overwatch."
        ),
        [],
    )
    assert asked == []
    assert values(draft) == {
        "site": "junction",
        "domain": "military",
        "attacker_units": 10,
        "defender_units": 4,
        "defender_mission": "delay",
        "duration_ticks": 18,
        "attacker_doctrine": "overwatch",
    }
    assert draft["attacker_units"]["quote"] == "platoon of 10"


def test_military_in_chinese_with_intelligence():
    draft, _ = RuleExtractor().extract(
        request(
            "攻佔山脊，限時 20 回合，我方投入 七 人。",
            "山脊上敵軍約 5 人，採守勢，任務為死守陣地。",
        ),
        [],
    )
    got = values(draft)
    assert got["site"] == "mountain" and got["attacker_units"] == 7
    assert got["defender_units"] == 5 and got["defender_doctrine"] == "defensive"
    assert got["defender_mission"] == "hold" and got["duration_ticks"] == 20
    assert draft["defender_units"]["source_id"] == "EIDEN-1"


def test_a_range_keeps_both_ends():
    draft, _ = RuleExtractor().extract(
        request("Clear the courtyard.", "between 3 and 6 hostiles inside"), []
    )
    assert draft["defender_units"]["value"] == 3
    assert draft["defender_units"]["alternatives"] == [3, 6]


def test_two_sources_that_differ_leave_both_open():
    draft, _ = RuleExtractor().extract(
        request("Clear the courtyard against 5 hostiles.", "8 hostiles seen"), []
    )
    assert draft["defender_units"]["value"] == 5
    assert draft["defender_units"]["alternatives"] == [5, 8]


def test_city_hazards_and_places():
    draft, _ = RuleExtractor().extract(
        request(
            "Sabotage of the North substation at tick 7; the city has 3 repair "
            "crews."
        ),
        [],
    )
    got = values(draft)
    assert got["hazard"] == "substation_failure" and got["hazard_target"] == "sub_north"
    assert got["hazard_onset_tick"] == 7 and got["repair_crews"] == 3


def test_airspace_in_chinese():
    draft, _ = RuleExtractor().extract(
        request("三波無人機，每波 4 架，低空，目標是發電廠。"), []
    )
    got = values(draft)
    assert got["site"] == "power_station" and got["waves"] == 3
    assert got["drones_per_wave"] == 4 and got["altitude"] == "low"
    assert got["target"] == "power_station"


def test_no_site_named_falls_back_to_retrieval():
    draft, _ = RuleExtractor().extract(
        request("Something happens."),
        [{"kind": "site", "doc_id": "site:mountain", "ref": {"site_id": "mountain"}}],
    )
    assert draft["site"]["value"] == "mountain"
    assert draft["site"]["source_id"] == "site:mountain"
    assert RuleExtractor().extract(request("Something happens."), [])[0] == {}


class Scripted:
    model_id = "scripted"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def complete(self, messages, schema, seed=0):
        self.asked.append((messages, schema))
        text = self.answers.pop(0)
        return Completion(
            text=text if isinstance(text, str) else json.dumps(text),
            model_id="scripted",
            weights_sha256="",
        )


def slot(value, quote="", source="N1", alternatives=None):
    return {
        "value": value,
        "quote": quote,
        "source": source,
        "alternatives": alternatives or [],
    }


def test_the_model_is_asked_twice_with_a_schema_and_its_answer_is_checked():
    model = Scripted(
        {"domain": slot("military"), "site": slot("junction", "bridge", "[N1]")},
        {
            "duration_ticks": slot(30, "30 turns"),
            "attacker_units": slot(12, "12 soldiers"),
            "defender_units": slot(99),  # out of range: dropped
            "defender_mission": slot("retreat"),  # not an option: dropped
            "attacker_doctrine": slot(None),
            "defender_doctrine": slot(
                "defensive", alternatives=["defensive", "overwatch"]
            ),
        },
    )
    extractor = LLMExtractor(model)
    draft, completions = extractor.extract(request("12 soldiers seize the bridge"), [])
    assert len(model.asked) == 2 and len(completions) == 2
    site_schema = model.asked[0][1]
    assert set(site_schema["required"]) == {"domain", "site"}
    field_schema = model.asked[1][1]
    assert "attacker_units" in field_schema["required"]
    assert values(draft) == {
        "domain": "military",
        "site": "junction",
        "duration_ticks": 30,
        "attacker_units": 12,
        "defender_doctrine": "defensive",
    }
    assert draft["site"]["source_id"] == "N1"
    assert draft["defender_doctrine"]["alternatives"] == ["defensive", "overwatch"]
    assert draft["attacker_units"]["extractor"] == "scripted"
    assert len(extractor.exchanges) == 2


def test_a_broken_answer_gives_an_empty_draft():
    draft, completions = LLMExtractor(Scripted("not json")).extract(request("x"), [])
    assert draft == {} and len(completions) == 1


def test_a_model_without_a_site_is_asked_once():
    model = Scripted({"domain": slot("city"), "site": slot(None)})
    draft, _ = LLMExtractor(model).extract(request("x"), [])
    assert values(draft) == {"domain": "city"} and len(model.asked) == 1
