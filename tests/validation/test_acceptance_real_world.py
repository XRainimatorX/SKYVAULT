"""Phase 24: the real-world acceptance passes only when the verdicts are honest."""

import copy
from functools import cache

import pytest

from skyvault.acceptance import real_world_checks as checks
from skyvault.validation import load_report
from skyvault.validation.tuning import calibrated_profiles


@cache
def report() -> dict:
    return load_report()


def run_with(monkeypatch, changed: dict) -> dict:
    monkeypatch.setattr(checks, "load_report", lambda: changed)
    return checks.historical_validation(None, {})


def test_the_committed_report_passes_and_states_each_verdict(monkeypatch):
    found = run_with(monkeypatch, copy.deepcopy(report()))
    assert found["passed"], found["evidence"]["problems"]
    cases = found["evidence"]["cases"]
    assert set(cases) == {"military_cdb90", "city_outage_duration"}
    for case in cases.values():
        assert case["verdict"] in ("validated", "not_validated")
        assert all("standard" in m for m in case["metrics"].values())


def test_a_verdict_that_does_not_follow_its_test_fails(monkeypatch):
    changed = copy.deepcopy(report())
    case = changed["cases"]["military_cdb90"]
    case["verdict"] = "not_validated" if case["test"]["passed"] else "validated"
    problems = run_with(monkeypatch, changed)["evidence"]["problems"]
    assert "military_cdb90: verdict does not follow its test result" in problems


def test_adopting_a_calibration_that_fails_the_test_fails(monkeypatch):
    changed = copy.deepcopy(report())
    case = changed["cases"]["city_outage_duration"]
    assert case["calibrated"]["test"]["passed"] is False
    case["calibration"]["adopted"] = True
    problems = run_with(monkeypatch, changed)["evidence"]["problems"]
    assert (
        "city_outage_duration: a calibration was adopted that fails the test"
        in problems
    )


def test_a_stale_report_fails(monkeypatch):
    changed = copy.deepcopy(report())
    metrics = changed["cases"]["city_outage_duration"]["test"]["metrics"]
    metrics["median_ratio"]["value"] += 0.5
    changed["cases"]["city_outage_duration"]["uncalibrated"]["test"]["metrics"] = (
        copy.deepcopy(metrics)
    )
    problems = run_with(monkeypatch, changed)["evidence"]["problems"]
    assert "city_outage_duration: the report is stale" in problems


def test_another_criteria_version_fails(monkeypatch):
    changed = copy.deepcopy(report())
    changed["criteria_version"] = "0.9"
    problems = run_with(monkeypatch, changed)["evidence"]["problems"]
    assert "the report was made under another criteria version" in problems


def test_a_registry_claiming_another_verdict_fails(monkeypatch):
    from skyvault.domains.city.calibration import load_calibration

    registry = copy.deepcopy(load_calibration())
    for entry in registry["coefficients"]:
        if "historical_validation" in entry:
            entry["historical_validation"]["verdict"] = "validated"
    monkeypatch.setattr(checks, "load_calibration", lambda: registry)
    problems = run_with(monkeypatch, copy.deepcopy(report()))["evidence"]["problems"]
    assert problems == [
        "repair.failure_ticks: registry says validated, the report not_validated"
    ]


def test_the_datasets_and_the_cosimulation_checks_pass():
    records = checks.historical_records(None, {})
    assert records["passed"] and len(records["evidence"]["datasets"]) == 5
    cosim = checks.external_cosimulation(None, {})
    assert cosim["passed"], cosim["evidence"]
    assert cosim["evidence"]["power_spent_at_tick"] is not None


def test_a_calibration_choice_changes_only_what_it_names():
    plain = calibrated_profiles({})
    changed = calibrated_profiles(
        {"morale.retreat_threshold": 65, "units.*.ammo": 2.0, "weapons.*.accuracy": 0.6}
    )
    assert changed["morale"]["retreat_threshold"] == 65
    assert (
        changed["units"]["rifleman"]["ammo"] == 2 * plain["units"]["rifleman"]["ammo"]
    )
    assert changed["weapons"]["rifle"]["accuracy"] == pytest.approx(
        0.6 * plain["weapons"]["rifle"]["accuracy"]
    )
    for key in ("terrain", "sensors", "formations"):
        assert changed[key] == plain[key]
    assert changed["morale"]["rally"] == plain["morale"]["rally"]
