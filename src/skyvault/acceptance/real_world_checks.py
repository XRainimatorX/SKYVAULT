"""Phase 24 acceptance: real-world input (Formal Spec §20 C, §20 D, §3.2, §11.3).

Important:
next_phases.md section 2 found these requirements of the Formal Spec still
open after Phase 23. Each check proves the capability on the committed data
and, for the historical validation, that the error standards registered in
criteria.json were applied and reported honestly: a check passes when a
model that misses its standard is reported as not validated, never when it
is described as validated. The verdicts themselves are evidence.
"""

import copy
from typing import Any

from ..domains.city.calibration import load_calibration
from ..domains.military.reference import reference_scenarios
from ..engine import SkyVaultEngine
from ..history import DATASETS, dataset_problems, provenance_source
from ..runtime import rebuild_world
from ..validation.run import city_metrics, load_criteria, load_report, military_rows
from ..validation.tuning import calibrated_profiles
from .service import Service

COSIM = {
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
    "outputs": {"state_of_charge": "energy_share", "depleted": "power_spent"},
}


def gis_space(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    from ..domains.city.geo import geo_city_scenarios
    from ..geo.site import grid_spec

    military = reference_scenarios()["military_gettysburg_001/v0.1.json"]
    city = geo_city_scenarios()["geo_new_orleans_001"]
    grid = military["world_contract"]["space_model"]
    network = city["world_contract"]["space_model"]
    rebuilt = grid_spec("gettysburg")["map"] == (
        military["world_contract"]["environment_state"]["terrain"]["rows"]
    )
    runs = {
        name: SkyVaultEngine(copy.deepcopy(scenario)).run()["evaluation_result"][
            "winner_or_result"
        ]
        for name, scenario in (("gettysburg", military), ("new_orleans", city))
    }
    return {
        "passed": rebuilt
        and grid["geo_reference"]["cell_size_m"] > 0
        and set(network["geo_reference"]["node_coordinates"]) == set(network["nodes"])
        and all(runs.values()),
        "evidence": {
            "grid": {"world": military["world_contract"]["world_id"],
                     "bbox": grid["geo_reference"]["bbox"],
                     "rebuilt_from_osm_and_elevation": rebuilt},
            "network": {"world": city["world_contract"]["world_id"],
                        "districts": len(network["nodes"]),
                        "sources": [x["id"] for x in
                                    network["geo_reference"]["sources"]]},
            "results": runs,
        },  # fmt: skip
    }


def historical_records(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    problems = {name: dataset_problems(name) for name in DATASETS}
    sources = {name: provenance_source(name) for name in DATASETS}
    return {
        "passed": len(DATASETS) >= 5
        and not any(problems.values())
        and all(src["source_type"] == "historical_record" for src in sources.values()),
        "evidence": {
            "datasets": {
                name: {"confidence": src["confidence"], "version": src["version"]}
                for name, src in sources.items()
            },
            "problems": {k: v for k, v in problems.items() if v},
        },
    }


def external_cosimulation(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    scenario = copy.deepcopy(reference_scenarios()["military_squad_001/v0.1.json"])
    unit = next(e for e in scenario["entities"] if e["faction"] == "RED")
    unit["capabilities"]["cosim"] = copy.deepcopy(COSIM)
    first = SkyVaultEngine(copy.deepcopy(scenario)).run()
    second = SkyVaultEngine(copy.deepcopy(scenario)).run()
    steps = [
        e
        for e in first["event_memory"]
        if e["target_entity_id"] == unit["entity_id"]
        and e["data"].get("reason") == "co-simulation"
    ]
    rebuilt = rebuild_world(first["initial_world_state"], first["event_memory"])
    spent = [e["time"] for e in steps if e["after_state"]["state"]["power_spent"]]
    same = (
        first["reproducibility"]["output_hash"]
        == second["reproducibility"]["output_hash"]
    )
    return {
        "passed": bool(steps)
        and rebuilt == first["final_world_state"]
        and same
        and bool(spent),
        "evidence": {
            "fmu": COSIM["fmu"],
            "steps": len(steps),
            "power_spent_at_tick": spent[0] if spent else None,
            "rebuilt_from_events": rebuilt == first["final_world_state"],
            "reproduced": same,
        },
    }


def historical_validation(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    criteria, report = load_criteria(), load_report()
    problems: list[str] = []
    if report["criteria_version"] != criteria["version"]:
        problems.append("the report was made under another criteria version")
    verdicts: dict[str, Any] = {}
    for name, case in criteria["cases"].items():
        found = report["cases"].get(name)
        if found is None:
            problems.append(f"{name}: not in the report")
            continue
        test = found["test"]
        if set(test["metrics"]) != set(case["metrics"]):
            problems.append(f"{name}: metrics differ from the criteria")
        if found["verdict"] != ("validated" if test["passed"] else "not_validated"):
            problems.append(f"{name}: verdict does not follow its test result")
        adopted = found["calibration"]["adopted"]
        if adopted and not found["calibrated"]["test"]["passed"]:
            problems.append(f"{name}: a calibration was adopted that fails the test")
        counted = found["calibrated"] if adopted else found["uncalibrated"]
        if counted["test"]["metrics"] != test["metrics"]:
            problems.append(f"{name}: the counted test is not the adopted one")
        verdicts[name] = {
            "verdict": found["verdict"],
            "calibration_adopted": adopted,
            "metrics": {
                metric: {
                    "value": v["value"],
                    "standard": case["metrics"][metric]["standard"],
                }
                for metric, v in test["metrics"].items()
            },
        }
    problems += _fresh(criteria, report)
    problems += _claims(report)
    return {
        "passed": not problems,
        "evidence": {"cases": verdicts, "problems": problems},
    }


def _fresh(criteria: dict[str, Any], report: dict[str, Any]) -> list[str]:
    """The report is what the code finds now: the city test and five battles rerun."""
    problems = []
    city = report["cases"]["city_outage_duration"]
    pick = city["calibration"]["chosen"] if city["calibration"]["adopted"] else None
    now = city_metrics(
        criteria["cases"]["city_outage_duration"], "test", pick and pick["repair"]
    )
    if now["metrics"] != city["test"]["metrics"]:
        problems.append("city_outage_duration: the report is stale")
    military = report["cases"]["military_cdb90"]
    adopted = military["calibration"]["adopted"]
    counted = military["calibrated"] if adopted else military["uncalibrated"]
    profiles = (
        calibrated_profiles(military["calibration"]["chosen"]) if adopted else None
    )
    rows = military_rows(criteria["cases"]["military_cdb90"], "test", profiles, limit=5)
    if rows != counted["test"]["rows"][:5]:
        problems.append("military_cdb90: the report is stale")
    return problems


def _claims(report: dict[str, Any]) -> list[str]:
    """No coefficient registry claims a verdict its case did not reach."""
    problems = []
    for entry in load_calibration()["coefficients"]:
        claim = entry.get("historical_validation")
        if claim is None:
            continue
        verdict = report["cases"][claim["case"]]["verdict"]
        if claim["verdict"] != verdict:
            problems.append(
                f"{entry['coefficient']}: registry says {claim['verdict']}, "
                f"the report {verdict}"
            )
    return problems


REAL_WORLD_CHECKS = {
    "gis_space": gis_space,
    "historical_records": historical_records,
    "external_cosimulation": external_cosimulation,
    "historical_validation": historical_validation,
}
