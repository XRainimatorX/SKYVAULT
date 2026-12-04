"""Phase 24: a real FMU (FMI 2.0 co-simulation) run with FMPy."""

import pytest

from skyvault.cosim import FmuModel, fmu_identity, fmu_path

FMU = fmu_path("EquipmentPower")
PAX = {
    "energy_capacity": 15.0,
    "heat_fraction": 0.75,
    "cooling_capacity": 4.0,
    "thermal_mass": 252.0,
}


def test_the_fmu_describes_itself():
    identity = fmu_identity(FMU)
    assert identity["model"] == "EquipmentPower"
    assert identity["fmi_version"] == "2.0"
    assert len(identity["sha256"]) == 64
    assert {"power", "state_of_charge", "temperature", "depleted"} <= set(
        identity["variables"]
    )


def test_energy_drawn_is_power_times_time():
    with FmuModel(FMU, PAX) as model:
        out = model.step({"power": 6.0}, 3600)
        assert out["energy_used"] == pytest.approx(6.0)
        assert out["state_of_charge"] == pytest.approx(1 - 6 / 15)
        assert out["depleted"] == 0.0
        out = model.step({"power": 6.0}, 1800)
        assert out["depleted"] == 0.0  # 9 kWh after 1.5 h
        out = model.step({"power": 6.0}, 3600)
    # 13.5 kWh usable (90% of 15): empty after 2.25 h, then nothing more is drawn
    assert out["depleted"] == 1.0
    assert out["energy_used"] == pytest.approx(13.5)


def test_heat_reaches_the_steady_state_the_cooling_allows():
    # heat 0.75 x 2 kW = 1.5 kW; cooling sheds 4 kW at 55 K over ambient,
    # so it settles at 25 + 1.5 / 4 x 55 = 45.6 C
    with FmuModel(FMU, {**PAX, "energy_capacity": 1000.0}) as model:
        for _ in range(48):
            out = model.step({"power": 2.0}, 1800)
    assert out["temperature"] == pytest.approx(25 + 1.5 / 4 * 55, abs=0.05)
    assert out["overheated"] == 0.0


def test_a_steady_state_above_the_limit_overheats():
    # heat 4.5 kW, steady state 25 + 4.5 / 4 x 55 = 86.9 C > 80 C
    with FmuModel(FMU, {**PAX, "energy_capacity": 1000.0}) as model:
        for _ in range(24):
            out = model.step({"power": 6.0}, 600)
    assert out["overheated"] == 1.0
    assert out["peak_temperature"] >= 80.0


def test_the_same_inputs_give_the_same_outputs():
    def run():
        with FmuModel(FMU, PAX) as model:
            return [model.step({"power": p}, 600) for p in (6, 1.5, 6, 6, 0, 3)]

    assert run() == run()


def test_unknown_names_are_refused():
    with pytest.raises(ValueError, match="no parameters"):
        FmuModel(FMU, {"warp_factor": 9})
    with FmuModel(FMU) as model, pytest.raises(ValueError, match="no inputs"):
        model.step({"throttle": 1.0}, 60)


def test_the_committed_fmu_carries_the_committed_source():
    import zipfile

    with zipfile.ZipFile(FMU) as bundle:
        packed = bundle.read("resources/EquipmentPower.py").decode("utf-8")
    source = FMU.parent / "src" / "EquipmentPower.py"
    assert packed == source.read_text(encoding="utf-8")


def test_the_virtual_test_adapter_answers_only_what_the_fmu_models():
    from skyvault.virtualtest.fmu import FmuSimulator
    from skyvault.virtualtest.profile import load_profile

    pax = load_profile("pax_test_001")
    simulator = FmuSimulator()
    both = simulator.simulate(pax, ["energy: margin -0.167", "heat: margin -0.111"])
    assert both["status"] == "answered" and both["unanswered"] == []
    # 13.5 kWh usable at 6 kW: 2.25 h; the heat limit comes first, at about 2.1 h
    assert both["answers"]["energy"]["hours_powered"] == 2.25
    assert both["answers"]["first_limit"] == "heat"
    assert 2.0 < both["answers"]["heat"]["overheats_at_hours"] < 2.25
    mixed = simulator.simulate(pax, ["energy: margin -0.167", "stability: margin 0.05"])
    assert mixed["status"] == "partially_answered"
    assert mixed["unanswered"] == ["stability: margin 0.05"]
    other = simulator.simulate(pax, ["stability: margin 0.05"])
    assert other["status"] == "not_applicable" and "answers" not in other
    bare = {**pax, "physical_parameters": {"mass": 420}}
    assert simulator.simulate(bare, ["energy: x"])["status"] == "not_run"
