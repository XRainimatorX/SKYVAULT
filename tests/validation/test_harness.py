"""Phase 24: the harness turns a record into a run as criteria.json writes it."""

import copy

import pytest

from skyvault.domains.military.profiles import load_profiles
from skyvault.validation import city, military
from skyvault.validation.run import load_criteria

CRITERIA = load_criteria()
HARNESS = CRITERIA["cases"]["military_cdb90"]["harness"]
PROFILES = load_profiles()
FLEURUS = {
    "isqno": "101",
    "name": "FLEURUS",
    "attacker_str": "46000",
    "defender_str": "73000",
    "attacker_cas": "4000",
    "defender_cas": "7000",
    "wina": "-1",
    "post1": "HD",
    "terra1": "R",
    "terra2": "M",
    "terra3": "",
}


def test_selection_and_split():
    assert military.usable(FLEURUS)
    assert not military.usable({**FLEURUS, "attacker_cas": ""})
    assert not military.usable({**FLEURUS, "defender_cas": "0"})
    assert not military.usable({**FLEURUS, "wina": ""})
    assert military.in_split({"isqno": "99"}, "test")
    assert military.in_split({"isqno": "101"}, "train")
    assert not military.in_split({"isqno": "101"}, "test")


@pytest.mark.parametrize(
    ("ratio", "counts"),
    [(1.0, (8, 8)), (0.63, (6, 10)), (3.0, (12, 4)), (20.0, (16, 2)), (0.05, (1, 10))],
)
def test_strength_is_scaled_at_the_force_ratio(ratio, counts):
    assert military.unit_counts(ratio, 16) == counts


def test_the_map_is_the_battles_own_and_the_defender_holds_its_posture():
    spec = military.engagement_spec(FLEURUS, HARNESS, PROFILES, 1)
    again = military.engagement_spec(FLEURUS, HARNESS, PROFILES, 2)
    assert spec["map"] == again["map"]  # the seed varies the run, not the ground
    assert len(spec["map"]) == 12 and {len(r) for r in spec["map"]} == {18}
    attackers, defenders = military.unit_counts(46000 / 73000, 16)
    sides = spec["factions"]
    assert sum(len(g["units"]) for g in sides["ATTACKER"]["groups"]) == attackers
    assert len(sides["DEFENDER"]["groups"]) == defenders
    # hasty defence: the defenders stand on hills
    for group in sides["DEFENDER"]["groups"]:
        x, y = group["anchor"]
        assert spec["map"][y][x] == "h"
    # rolling, mixed ground: only hills and forest are mixed in; the start is open
    assert set("".join(spec["map"])) <= {".", "h", "f"}
    assert all(row[:3] == "..." for row in spec["map"])
    flat = military.engagement_spec(
        {**FLEURUS, "terra1": "F", "terra2": "B", "post1": "FD"}, HARNESS, PROFILES, 1
    )
    assert set("".join(flat["map"])) == {".", "B"}


def _package(scenario, hp, on_objective=False):
    final = {}
    for entity in scenario["entities"]:
        state = dict(
            entity["state"], hp=hp.get(entity["entity_id"], entity["state"]["hp"])
        )
        position = entity["position"]
        if on_objective and entity["faction"] == "ATTACKER":
            position = [15, 5]
        final[entity["entity_id"]] = {**entity, "state": state, "position": position}
    return {"final_world_state": {"tick": 30, "entities": final}}


def test_who_won_and_what_each_side_lost():
    from skyvault.domains.military.scenario import build_scenario

    scenario = build_scenario(
        military.engagement_spec(FLEURUS, HARNESS, PROFILES, 1), PROFILES
    )
    attackers = [
        e["entity_id"] for e in scenario["entities"] if e["faction"] == "ATTACKER"
    ]
    defenders = [
        e["entity_id"] for e in scenario["entities"] if e["faction"] == "DEFENDER"
    ]
    # every attacker loses 10 hp, every defender 20: the defender keeps less
    hp = {a: 20 for a in attackers} | {d: 10 for d in defenders}
    result = military.judge(_package(scenario, hp), scenario)
    assert result == {
        "attacker_win": True,
        "attacker_lost": 10 * len(attackers),
        "defender_lost": 20 * len(defenders),
    }
    # the other way round, and nobody on the objective: the defender holds
    hp = {a: 10 for a in attackers} | {d: 20 for d in defenders}
    assert not military.judge(_package(scenario, hp), scenario)["attacker_win"]
    # equal shares are no win
    assert not military.judge(_package(scenario, {}), scenario)["attacker_win"]


def test_dark_spells_from_power_events():
    def event(time, district, powered):
        return {
            "time": time,
            "target_entity_id": district,
            "data": {"powered": powered},
        }

    package = {
        "event_memory": [
            event(1, "a", True),
            event(4, "a", False),
            event(5, "b", False),
            event(9, "a", True),
            {"time": 9, "target_entity_id": "a", "data": {"other": 1}},
            event(12, "a", False),
        ]
    }
    assert city.dark_spells(package) == [("a", 4, 9), ("a", 12, None), ("b", 5, None)]


def test_hours_per_unit_of_time():
    def scenario(model):
        return {"world_contract": {"time_model": model}}

    assert city.hours_per_time(scenario({"type": "tick", "max_ticks": 30}), 6) == 6
    hybrid = {"type": "phase_event_hybrid", "phase_length": "6_hours"}
    assert city.hours_per_time(scenario(hybrid), 6) == 1.0


def test_the_outage_selection():
    base = {
        "year": "2019",
        "event_type": "Severe Weather",
        "customers": "60000",
        "hours": "30",
    }
    records = [
        base,
        {**base, "year": "2010"},
        {**base, "event_type": "Vandalism"},
        {**base, "customers": "49999"},
        {**base, "customers": ""},
        {**base, "hours": ""},
        {**base, "hours": str(24 * 61)},
        {**base, "event_type": "Severe Weather - Thunderstorms", "hours": "2.5"},
    ]
    assert city.historical_hours(copy.deepcopy(records), 2018, 2023) == [30.0, 2.5]
