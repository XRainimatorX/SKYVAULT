"""Phase 24: an FMU stepped with the world, its results entering as events."""

import copy

from skyvault.domains.military.profiles import load_profiles
from skyvault.domains.military.reference import reference_scenarios
from skyvault.engine import SkyVaultEngine
from skyvault.runtime import rebuild_world

BINDING = {
    "fmu": "EquipmentPower",
    "parameters": {
        "energy_capacity": 2.0,
        "heat_fraction": 0.5,
        "cooling_capacity": 2.0,
        "thermal_mass": 200.0,
    },
    "input": "power",
    "load": {"move": 6.0, "attack": 4.0},
    "default_load": 1.0,
    "step_seconds": 600,
    "outputs": {
        "state_of_charge": "energy_share",
        "temperature": "temperature_c",
        "depleted": "power_spent",
    },
}


def bound_scenario():
    scenario = copy.deepcopy(reference_scenarios()["military_squad_001/v0.1.json"])
    unit = next(e for e in scenario["entities"] if e["faction"] == "RED")
    unit["capabilities"]["cosim"] = copy.deepcopy(BINDING)
    return scenario, unit["entity_id"]


def steps_of(package, unit_id):
    return [
        e
        for e in package["event_memory"]
        if e["target_entity_id"] == unit_id
        and e["data"].get("reason") == "co-simulation"
    ]


def test_the_fmu_steps_once_a_tick_and_its_outputs_are_events():
    scenario, unit_id = bound_scenario()
    package = SkyVaultEngine(copy.deepcopy(scenario)).run()
    steps = steps_of(package, unit_id)
    assert steps, "no co-simulation step was recorded"
    ticks = [e["time"] for e in steps]
    assert ticks == sorted(set(ticks))
    shares = [e["after_state"]["state"]["energy_share"] for e in steps]
    assert shares == sorted(shares, reverse=True) and shares[0] < 1.0
    first = steps[0]["data"]
    assert first["fmu"] == "EquipmentPower" and "power" in first["input"]


def test_a_spent_battery_stops_the_unit():
    scenario, unit_id = bound_scenario()
    package = SkyVaultEngine(copy.deepcopy(scenario)).run()
    spent = [
        e["time"]
        for e in steps_of(package, unit_id)
        if e["after_state"]["state"]["power_spent"] >= 1
    ]
    assert spent, "2 kWh at up to 6 kW should run out within the run"
    after = [
        e
        for e in package["event_memory"]
        if e["source"]["actor_id"] == unit_id
        and e["event_type"] in ("MOVE", "ATTACK", "MISS")
        and e["time"] > spent[0]
    ]
    assert after == []


def test_the_world_rebuilds_from_events_without_the_fmu():
    scenario, _ = bound_scenario()
    package = SkyVaultEngine(copy.deepcopy(scenario)).run()
    rebuilt = rebuild_world(package["initial_world_state"], package["event_memory"])
    assert rebuilt == package["final_world_state"]


def test_a_cosimulated_run_reproduces():
    scenario, _ = bound_scenario()
    first = SkyVaultEngine(copy.deepcopy(scenario)).run()
    second = SkyVaultEngine(copy.deepcopy(scenario)).run()
    assert (
        first["reproducibility"]["output_hash"]
        == second["reproducibility"]["output_hash"]
    )


def test_without_a_binding_nothing_changes():
    scenario = copy.deepcopy(reference_scenarios()["military_squad_001/v0.1.json"])
    package = SkyVaultEngine(copy.deepcopy(scenario)).run()
    assert not any(
        e["data"].get("reason") == "co-simulation" for e in package["event_memory"]
    )
    assert load_profiles()  # the pack still loads its profiles


def test_the_virtual_test_binds_the_fmu_instead_of_a_fixed_endurance():
    from skyvault.virtualtest.profile import load_profile, load_rules
    from skyvault.virtualtest.tactical import unit_changes

    rules = load_rules()
    pax = load_profile("pax_test_001")
    unit = next(
        e
        for e in reference_scenarios()["military_squad_001/v0.1.json"]["entities"]
        if e["faction"] == "RED"
    )
    fixed = unit_changes(pax, rules, unit, 25)
    bound = unit_changes(pax, rules, unit, 25, cosim=True)
    assert "endurance_ticks" in fixed["capabilities"]
    assert "cosim" not in fixed["capabilities"]
    binding = bound["capabilities"]["cosim"]
    assert "endurance_ticks" not in bound["capabilities"]
    assert binding["load"]["move"] == 6.0 and binding["default_load"] == 1.8
    assert binding["step_seconds"] == float(rules["tick_minutes"]) * 60
    assert binding["parameters"]["heat_fraction"] == 0.75
    # without the parameters the FMU needs there is nothing to bind
    bare = copy.deepcopy(pax)
    del bare["physical_parameters"]["cooling_capacity"]
    assert (
        "cosim" not in unit_changes(bare, rules, unit, 25, cosim=True)["capabilities"]
    )


def test_the_load_follows_what_the_unit_did_last():
    scenario, unit_id = bound_scenario()
    package = SkyVaultEngine(copy.deepcopy(scenario)).run()
    last_action = None
    checked = set()
    for event in package["event_memory"]:
        data = event["data"]
        if (
            event["target_entity_id"] == unit_id
            and data.get("reason") == "co-simulation"
        ):
            expected = BINDING["load"].get(last_action or "", BINDING["default_load"])
            assert data["input"] == {"power": expected}
            checked.add(expected)
        after = event.get("after_state") or {}
        if after.get("entity_id") == unit_id:
            last_action = after["state"].get("last_action", last_action)
    assert {6.0, 1.0} <= checked  # it both moved and did something else
