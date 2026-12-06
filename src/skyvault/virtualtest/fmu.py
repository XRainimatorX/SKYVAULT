"""The FMU adapter: require_external_simulation answered by a real FMU.

Important:
FmuSimulator implements external.ExternalSimulator for the energy and heat
questions (the rest are handed back unanswered). It runs
data/fmu/EquipmentPower.fmu (a battery and a thermal mass, FMI 2.0
co-simulation, authored with pythonfmu, run with FMPy) through the profile's
declared duty: power_requirement for the declared endurance. Physics-lite
compares steady states; the FMU integrates the transient, so it can say
which limit is reached first, and when.

Parameters come from the profile's physical_parameters:
    energy_capacity (kWh), power_requirement (kW), heat_output (kW),
    cooling_capacity (kW), endurance (h), mass (kg)
and thermal_mass (kJ/K) when given, otherwise mass x SPECIFIC_HEAT, an
assumption recorded in the answer. Without the parameters the questions
come back unanswered (status not_run) with the missing names.
"""

from typing import Any

from ..cosim import FmuModel, fmu_identity, fmu_path

SPECIFIC_HEAT = 0.6  # kJ / (kg K): steel ~0.5, aluminium ~0.9 (assumption)
USABLE_FRACTION = 0.9  # share of the battery the duty may draw (assumption)
STEP_SECONDS = 60.0
# the checks this FMU models; a question about any other is handed back
COVERS = ("energy", "heat")
NEEDED = (
    "energy_capacity",
    "power_requirement",
    "heat_output",
    "cooling_capacity",
    "endurance",
)


class FmuSimulator:
    """Answers the energy and heat questions with the EquipmentPower FMU."""

    name = "fmu:EquipmentPower"

    def __init__(self, fmu: str = "EquipmentPower"):
        self.path = fmu_path(fmu)

    def parameters(self, physical: dict[str, Any]) -> dict[str, float]:
        power = float(physical["power_requirement"])
        mass = physical.get("mass")
        thermal = physical.get("thermal_mass")
        if thermal is None:
            thermal = float(mass) * SPECIFIC_HEAT if mass else 1000.0
        return {
            "energy_capacity": float(physical["energy_capacity"]),
            "usable_fraction": USABLE_FRACTION,
            "heat_fraction": float(physical["heat_output"]) / power if power else 0.0,
            "cooling_capacity": float(physical["cooling_capacity"]),
            "thermal_mass": float(thermal),
        }

    def simulate(self, profile: dict[str, Any], questions: list[str]) -> dict[str, Any]:
        """
        status answered: every question is about energy or heat; partially_
        answered: some are; not_applicable: none is (the FMU is not run);
        not_run: the profile lacks what the FMU needs.
        """
        covered = [q for q in questions if q.split(":", 1)[0].strip() in COVERS]
        others = [q for q in questions if q not in covered]
        if not covered:
            return {
                "simulator": self.name,
                "status": "not_applicable",
                "questions": list(questions),
                "unanswered": others,
                "note": "this FMU models energy and heat only",
            }
        physical = profile.get("physical_parameters", {})
        missing = [name for name in NEEDED if physical.get(name) is None]
        if missing:
            return {
                "simulator": self.name,
                "status": "not_run",
                "questions": list(questions),
                "note": f"the FMU needs {missing}",
            }
        parameters = self.parameters(physical)
        power = float(physical["power_requirement"])
        endurance_h = float(physical["endurance"])
        depleted_at = overheated_at = None
        peak = 0.0
        with FmuModel(self.path, parameters) as model:
            steps = int(round(endurance_h * 3600 / STEP_SECONDS))
            for index in range(1, steps + 1):
                out = model.step({"power": power}, STEP_SECONDS)
                hours = round(index * STEP_SECONDS / 3600, 4)
                peak = max(peak, out["temperature"])
                if depleted_at is None and out["depleted"] >= 1:
                    depleted_at = hours
                if overheated_at is None and out["overheated"] >= 1:
                    overheated_at = hours
            final = model.read()
        powered = depleted_at if depleted_at is not None else endurance_h
        first = _first_limit(depleted_at, overheated_at)
        identity = fmu_identity(self.path)
        return {
            "simulator": self.name,
            "status": "answered" if not others else "partially_answered",
            "questions": list(questions),
            "answered": covered,
            "unanswered": others,
            "model": {
                k: identity[k] for k in ("model", "fmi_version", "guid", "sha256")
            },
            "duty": {
                "power_kw": power,
                "hours": endurance_h,
                "step_seconds": STEP_SECONDS,
            },
            "parameters": parameters,
            "answers": {
                "energy": {
                    "hours_powered": round(powered, 4),
                    "declared_endurance": endurance_h,
                    "margin": round(powered / endurance_h - 1, 4),
                    "state_of_charge_left": round(final["state_of_charge"], 4),
                },
                "heat": {
                    "peak_temperature_c": round(peak, 2),
                    "limit_c": 80.0,
                    "overheats_at_hours": overheated_at,
                },
                "first_limit": first,
            },
            "assumptions": [
                f"thermal mass = mass x {SPECIFIC_HEAT} kJ/(kg K) unless the "
                "profile gives thermal_mass",
                f"{int(USABLE_FRACTION * 100)}% of the battery is usable",
                "cooling sheds cooling_capacity at the 80 C limit, in proportion "
                "to the rise over 25 C",
            ],
        }


def _first_limit(depleted: float | None, overheated: float | None) -> str:
    if depleted is None and overheated is None:
        return "none"
    if overheated is None or (depleted is not None and depleted < overheated):
        return "energy"
    return "heat"
