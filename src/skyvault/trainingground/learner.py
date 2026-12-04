"""The learner's seat in the engine: an observing policy fed by the training ground.

Important:
The engine treats it like any outside system (Phase 5 / 6): it gets one
unit's TAC_ANGEL observation at the moment that unit decides and answers
with an order. The order comes from the indices the training ground set
for this tick; the observation the engine handed over is kept, so a
transition records exactly what the unit saw when it acted.
"""

from typing import Any

from .actions import decode


class LearnerSeat:
    """Orders by unit for the current tick; what each unit saw when it decided."""

    system_id = "TRAINING_GROUND"
    observer_profile = "TAC_ANGEL"

    def __init__(self) -> None:
        self.choices: dict[str, int] = {}
        self.objective: list[list[int]] | None = None
        self.seen: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any] | None] = {}

    def decide_from_observation(
        self, observation: dict[str, Any]
    ) -> dict[str, Any] | None:
        unit = observation["viewpoint"]["actor_id"]
        self.seen[unit] = observation
        index = self.choices.get(unit, 0)
        order = decode(index, observation, self.objective)
        self.orders[unit] = order
        return order
