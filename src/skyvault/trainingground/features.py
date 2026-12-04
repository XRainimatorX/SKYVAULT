"""An observation as a fixed-length vector a learner can use.

Important:
Built from the observation alone (never the world), each value scaled to
about 0–1 or −1–1. FEATURES names every position; a missing value (no
enemy seen, no objective) is 0 with its own "has_" flag set to 0.
"""

from typing import Any

from .actions import HP_ORDER, chebyshev, me_of, visible_enemies

FEATURES = (
    "hp",
    "ammo",
    "morale",
    "suppression",
    "x",
    "y",
    "has_enemy",
    "enemy_dx",
    "enemy_dy",
    "enemy_distance",
    "enemy_in_range",
    "enemy_hurt",
    "visible_enemies",
    "remembered_enemies",
    "allies_active",
    "has_objective",
    "objective_dx",
    "objective_dy",
    "on_objective",
    "time",
)


def encode(
    observation: dict[str, Any],
    width: int,
    height: int,
    objective: list[list[int]] | None,
    max_ticks: int,
    start_hp: float = 30.0,
) -> list[float]:
    """The FEATURES of one unit's observation, in order (hp relative to start_hp)."""
    me = me_of(observation)
    known = observation["visible_world_state"]["known_entities"]
    state, caps = me.get("state") or {}, me.get("capabilities") or {}
    span = float(max(width, height))
    out = {name: 0.0 for name in FEATURES}
    out["hp"] = max(0.0, float(state.get("hp", 0))) / max(1.0, float(start_hp))
    out["ammo"] = float(state.get("ammo", 0)) / max(1.0, float(caps.get("max_ammo", 1)))
    out["morale"] = float(state.get("morale", 0)) / 100
    out["suppression"] = float(state.get("suppression", 0)) / 100
    position = me["position"]
    if position is not None:
        out["x"], out["y"] = position[0] / max(1, width - 1), position[1] / max(
            1, height - 1
        )
        enemies = visible_enemies(observation)
        if enemies:
            nearest = enemies[0]
            out["has_enemy"] = 1.0
            out["enemy_dx"] = (nearest["position"][0] - position[0]) / span
            out["enemy_dy"] = (nearest["position"][1] - position[1]) / span
            distance = chebyshev(position, nearest["position"])
            out["enemy_distance"] = distance / span
            out["enemy_in_range"] = float(distance <= int(caps.get("attack_range", 1)))
            out["enemy_hurt"] = HP_ORDER.get(nearest.get("hp_band") or "intact", 0) / 2
        if objective:
            tx, ty = min(objective, key=lambda c: (chebyshev(position, c), c))
            out["has_objective"] = 1.0
            out["objective_dx"] = (tx - position[0]) / span
            out["objective_dy"] = (ty - position[1]) / span
            out["on_objective"] = float(list(position) in [list(c) for c in objective])
    out["visible_enemies"] = (
        sum(1 for e in known if e["relation"] == "enemy" and e["status"] == "visible")
        / 10
    )
    out["remembered_enemies"] = (
        sum(1 for e in known if e["relation"] == "enemy" and e["status"] == "stale")
        / 10
    )
    out["allies_active"] = (
        sum(1 for e in known if e["relation"] == "ally" and e["status"] == "active")
        / 10
    )
    out["time"] = float(observation["time"]) / max(1, max_ticks)
    return [round(out[name], 6) for name in FEATURES]
