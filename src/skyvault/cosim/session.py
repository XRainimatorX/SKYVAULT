"""The FMU instances of one running world.

Important:
A unit is co-simulated when its capabilities carry a binding:

    "cosim": {
        "fmu": "EquipmentPower",            data/fmu/<name>.fmu (or a path)
        "parameters": {...},                set before the FMU starts
        "input": "power",                   the FMU input fed each tick
        "load": {"move": 6.0, "wait": 1.5}  input value by the unit's last action
        "default_load": 1.5,                when the last action is not listed
        "step_seconds": 600,                one tick of world time
        "outputs": {"state_of_charge": "energy_share", ...}  FMU output -> state key
    }

Each tick the domain's upkeep asks step() for the unit: the FMU advances one
tick with the load of what the unit did last, and the chosen outputs come
back as a state change the handler records as an event. The FMU's own state
lives here, outside the world, for as long as the world object does; it is
deterministic, so the same run steps it the same way.
"""

import weakref
from typing import Any

from .fmu import FmuModel, fmu_path

# keyed by id(world): a WorldState compares by value and is not hashable; the
# finalizer frees the FMUs and drops the entry before the id can be reused
_SESSIONS: "dict[int, CoSimulation]" = {}


class CoSimulation:
    """FMU instances by entity id, created on first use and freed with the world."""

    def __init__(self) -> None:
        self.models: dict[str, FmuModel] = {}
        self.ticks: dict[str, int] = {}

    def model(self, entity_id: str, binding: dict[str, Any]) -> FmuModel:
        if entity_id not in self.models:
            self.models[entity_id] = FmuModel(
                fmu_path(str(binding["fmu"])), dict(binding.get("parameters", {}))
            )
            self.ticks[entity_id] = 0
        return self.models[entity_id]

    def step(
        self, entity_id: str, binding: dict[str, Any], last_action: str | None
    ) -> dict[str, Any]:
        """
        {input, load, outputs}: advance the unit's FMU by one tick under the
        load its last action asks for, and the bound outputs renamed to the
        state keys they are written to.
        """
        model = self.model(entity_id, binding)
        loads = binding.get("load", {})
        load = float(loads.get(last_action or "", binding.get("default_load", 0.0)))
        result = model.step({binding["input"]: load}, float(binding["step_seconds"]))
        self.ticks[entity_id] += 1
        outputs = {
            key: round(result[name], 6)
            for name, key in sorted(binding.get("outputs", {}).items())
        }
        return {"input": binding["input"], "load": load, "outputs": outputs}

    def close(self) -> None:
        for model in self.models.values():
            model.close()
        self.models.clear()


def session_for(world: Any) -> CoSimulation:
    """The co-simulation of this world object, made on first use."""
    key = id(world)
    session = _SESSIONS.get(key)
    if session is None:
        session = CoSimulation()
        _SESSIONS[key] = session
        weakref.finalize(world, _release, key)
    return session


def _release(key: int) -> None:
    session = _SESSIONS.pop(key, None)
    if session is not None:
        session.close()
