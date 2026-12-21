"""Phase 26: a draft laid over a site becomes a world the builders accept."""

import pytest

from skyvault.domains.military.profiles import load_profiles
from skyvault.worldgen.compose import (
    GenerationError,
    build,
    compose,
    composition,
    documents,
    template_values,
)
from skyvault.worldgen.draft import coerce, sites, template

SITES = sites()


def test_every_site_template_reads_back_its_own_values():
    assert template_values(SITES["junction"]) == {
        "domain": "military",
        "site": "junction",
        "duration_ticks": 25,
        "attacker_units": 5,
        "defender_units": 4,
        "attacker_doctrine": "aggressive",
        "defender_doctrine": "defensive",
        "defender_mission": "delay",
    }
    assert template_values(SITES["new_orleans"])["hazard"] == "flood"
    assert template_values(SITES["new_orleans"])["hazard_target"] == "new_orleans_east"
    assert "hazard" not in template_values(SITES["harbor_city"])
    assert template_values(SITES["power_station"])["waves"] == 2


@pytest.mark.parametrize("site_id", sorted(SITES))
def test_an_empty_draft_is_the_template(site_id):
    site = SITES[site_id]
    spec = compose({}, site, "gen_x", "purpose")
    original = template(site)
    for key in ("scenario_id", "purpose", "description", "scenario_version"):
        spec.pop(key, None)
        original.pop(key, None)
    assert spec == original


@pytest.mark.parametrize("site_id", sorted(SITES))
def test_every_site_builds_publishes_and_compiles(site_id):
    site = SITES[site_id]
    compiled = build(compose({}, site, f"gen_{site_id}", "p"), site["domain"])
    world, scenario, again = documents(
        compiled, {"sources": []}, {"assumptions": [], "critical_assumptions": []}
    )
    assert world["world_id"] == compiled["world_contract"]["world_id"]
    assert scenario["identity"]["scenario_id"] == f"gen_{site_id}"
    assert again["runtime"]["max_ticks"] == compiled["runtime"]["max_ticks"]


def test_composition_has_a_leader_and_a_gun_in_four():
    assert composition(1) == ["rifleman"]
    assert composition(5) == [
        "squad_leader",
        "rifleman",
        "rifleman",
        "machine_gunner",
        "rifleman",
    ]
    assert composition(9).count("machine_gunner") == 2


def test_military_counts_are_placed_on_open_ground_without_overlap():
    site = SITES["junction"]
    spec = compose(
        {
            "attacker_units": 12,
            "defender_units": 2,
            "defender_mission": "hold",
            "attacker_doctrine": "overwatch",
            "duration_ticks": 40,
        },
        site,
        "gen_m",
        "p",
    )
    red, blue = spec["factions"]["RED"], spec["factions"]["BLUE"]
    assert sum(len(g["units"]) for g in red["groups"]) == 12
    assert sum(len(g["units"]) for g in blue["groups"]) == 2
    anchors = [tuple(g["anchor"]) for f in (red, blue) for g in f["groups"]]
    assert len(set(anchors)) == len(anchors)
    terrain = load_profiles()["terrain"]
    blocked = {t["symbol"] for t in terrain.values() if t["move_cost"] is None}
    assert all(spec["map"][y][x] not in blocked for x, y in anchors)
    assert blue["mission"] == {"type": "hold", "objective": [[11, 4]], "deadline": 40}
    assert red["mission"]["deadline"] == 40 and red["doctrine"] == "overwatch"
    assert spec["max_ticks"] == 40
    scenario = build(spec, "military")
    units = [e for e in scenario["entities"] if e.get("faction") in ("RED", "BLUE")]
    assert len(units) == 14


def test_a_side_the_draft_does_not_change_stays_as_written():
    site = SITES["courtyard"]
    spec = compose({"defender_units": 3}, site, "gen_c", "p")
    assert (
        spec["factions"]["RED"]["groups"] == template(site)["factions"]["RED"]["groups"]
    )


def test_city_hazards():
    site = SITES["harbor_city"]
    flood = compose(
        {
            "hazard": "flood",
            "hazard_target": "harbor",
            "hazard_onset_tick": 3,
            "hazard_duration_ticks": 10,
            "hazard_severity": 0.7,
            "repair_crews": 3,
        },
        site,
        "gen_f",
        "p",
    )
    assert flood["disasters"] == [
        {
            "type": "flood",
            "tick": 3,
            "district": "harbor",
            "severity": 0.7,
            "duration": 10,
        }
    ]
    assert [c["id"] for c in flood["forces"]["repair_crews"]] == [
        "crew_1",
        "crew_2",
        "crew_3",
    ]
    cut = compose(
        {
            "hazard": "substation_failure",
            "hazard_target": "sub_south",
            "hazard_onset_tick": 5,
        },
        site,
        "gen_s",
        "p",
    )
    assert cut["incidents"] == [
        {"tick": 5, "type": "substation_failure", "target": "sub_south"}
    ]
    build(cut, "city")
    with pytest.raises(GenerationError, match="no substation"):
        compose(
            {"hazard": "substation_failure", "hazard_target": "harbor"}, site, "g", "p"
        )
    with pytest.raises(GenerationError, match="no district"):
        compose({"hazard": "fire", "hazard_target": "sub_south"}, site, "g", "p")


def test_airspace_waves():
    site = SITES["power_station"]
    spec = compose(
        {
            "waves": 3,
            "drones_per_wave": 5,
            "altitude": "medium",
            "first_wave_tick": 4,
            "target": "command_post",
        },
        site,
        "gen_a",
        "p",
    )
    assert [w["tick"] for w in spec["threats"]] == [4, 12, 20]
    assert all(len(w["from"]) == 5 for w in spec["threats"])
    assert all(
        w["altitude"] == "medium" and w["target"] == "command_post"
        for w in spec["threats"]
    )
    for wave in spec["threats"]:
        assert len({tuple(p) for p in wave["from"]}) == 5
    build(spec, "airspace")
    with pytest.raises(GenerationError, match="after the run ends"):
        compose({"waves": 4, "first_wave_tick": 20}, site, "g", "p")


def test_values_that_do_not_fit_are_refused_by_coerce():
    site = SITES["harbor_city"]
    assert coerce("attacker_units", 17) is None
    assert coerce("attacker_units", 2.5) is None
    assert coerce("attacker_units", "6") == 6
    assert coerce("hazard_severity", 1.2) is None
    assert coerce("altitude", "HIGH") is None
    assert coerce("hazard_target", "harbor", site) == "harbor"
    assert coerce("hazard_target", "atlantis", site) is None
    assert coerce("site", "Mountain") == "mountain"
    assert coerce("unknown", 1) is None
