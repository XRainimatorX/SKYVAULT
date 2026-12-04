"""Rewards = what a learner is paid for, written as a versioned spec.

Important:
A reward spec weighs quantities read from the world after each tick (the
training ground is outside the learner, so it may read the world): hp the
enemy lost and the side lost, units destroyed on each side, ticks a unit
of the side holds the objective, orders the engine refused, and at the end
whether the side's mission was achieved, plus objective_progress: how many
cells closer the side's living units came to the objective on average (a
potential-based shaping term, Ng et al. 1999: it does not change which
policy is best, only how soon a learner finds that moving matters — a
first version without it taught the learner to stay out of range and do
nothing, the passivity Phase 7 flags as score gaming). The whole side shares one reward
(a team game); every term and its weight is recorded with each dataset.
"""

from typing import Any

DEFAULT_REWARD: dict[str, Any] = {
    "reward_id": "team_attrition_objective",
    "version": "1.0",
    "weights": {
        "enemy_hp_lost": 0.02,
        "own_hp_lost": -0.02,
        "enemy_destroyed": 0.5,
        "own_destroyed": -0.5,
        "objective_held": 0.05,
        "rejected_order": -0.02,
        "objective_progress": 0.1,
        "mission_achieved": 3.0,
    },
}


def side_totals(
    entities: dict[str, Any], faction: str, objective: list[list[int]] | None = None
) -> dict[str, float]:
    """
    {own_hp, enemy_hp, own_alive, enemy_alive, own_distance} from an entity
    table; own_distance is the mean Chebyshev distance of the side's living
    units to the nearest objective cell (0 without an objective or units).
    """
    out = {"own_hp": 0.0, "enemy_hp": 0.0, "own_alive": 0.0, "enemy_alive": 0.0}
    distances = []
    for entity in entities.values():
        mine = entity["faction"] == faction
        if mine and objective and entity["state"].get("status", "active") == "active":
            x, y = entity["position"]
            distances.append(min(max(abs(x - c[0]), abs(y - c[1])) for c in objective))
        mine = entity["faction"] == faction
        alive = entity["state"].get("status", "active") == "active"
        hp = max(0.0, float(entity["state"].get("hp", 0)))
        out["own_hp" if mine else "enemy_hp"] += hp
        out["own_alive" if mine else "enemy_alive"] += float(alive)
    out["own_distance"] = sum(distances) / len(distances) if distances else 0.0
    return out


def tick_terms(
    before: dict[str, float],
    after: dict[str, float],
    held: int,
    rejected: int,
) -> dict[str, float]:
    """The per-tick quantities a reward spec weighs."""
    return {
        "enemy_hp_lost": before["enemy_hp"] - after["enemy_hp"],
        "own_hp_lost": before["own_hp"] - after["own_hp"],
        "enemy_destroyed": before["enemy_alive"] - after["enemy_alive"],
        "own_destroyed": before["own_alive"] - after["own_alive"],
        "objective_held": float(held),
        "rejected_order": float(rejected),
        "objective_progress": (
            before["own_distance"] - after["own_distance"]
            if after["own_alive"] and before["own_alive"]
            else 0.0
        ),
        "mission_achieved": 0.0,
    }


def score(terms: dict[str, float], spec: dict[str, Any]) -> float:
    """Σ weight × term, rounded to 6 places."""
    weights = spec["weights"]
    unknown = sorted(set(weights) - set(terms))
    if unknown:
        raise ValueError(f"reward spec weighs unknown terms {unknown}")
    return round(sum(float(weights[k]) * float(terms[k]) for k in weights), 6)
