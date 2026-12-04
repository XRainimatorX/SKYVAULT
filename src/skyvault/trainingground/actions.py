"""The training ground's fixed action table: an integer becomes an order.

Important:
A learner chooses an index; decode turns it into an order from what the
unit's observation shows, and the engine validates it like any outside
system's order (Phase 6) — a refused move is an ACTION_REJECTED event, not
a crash. mask says which indices make sense now (an attack needs a visible
enemy in range, supply a logistics unit and a hurt ally next to it);
the engine never relies on the mask.
"""

from typing import Any

DIRECTIONS = {
    "n": (0, -1),
    "ne": (1, -1),
    "e": (1, 0),
    "se": (1, 1),
    "s": (0, 1),
    "sw": (-1, 1),
    "w": (-1, 0),
    "nw": (-1, -1),
}
ACTIONS: tuple[str, ...] = (
    "wait",
    *(f"move_{d}" for d in DIRECTIONS),
    "attack_nearest",
    "attack_weakest",
    "advance_objective",
    "supply",
)
HP_ORDER = {"intact": 0, "damaged": 1, "critical": 2}


def me_of(observation: dict[str, Any]) -> dict[str, Any]:
    known = observation["visible_world_state"]["known_entities"]
    return next(e for e in known if e["relation"] == "self")


def chebyshev(a: list[int], b: list[int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def visible_enemies(observation: dict[str, Any]) -> list[dict[str, Any]]:
    """Enemies seen this tick, nearest first (then by id)."""
    known = observation["visible_world_state"]["known_entities"]
    me = me_of(observation)
    found = [
        e
        for e in known
        if e["relation"] == "enemy" and e["status"] == "visible" and e["position"]
    ]
    return sorted(
        found, key=lambda e: (chebyshev(me["position"], e["position"]), e["entity_id"])
    )


def in_range(observation: dict[str, Any]) -> list[dict[str, Any]]:
    me = me_of(observation)
    reach = int((me["capabilities"] or {}).get("attack_range", 1))
    return [
        e
        for e in visible_enemies(observation)
        if chebyshev(me["position"], e["position"]) <= reach
    ]


def hurt_neighbours(observation: dict[str, Any]) -> list[dict[str, Any]]:
    """Allies next to the unit short of ammunition (what a supply can fix)."""
    known = observation["visible_world_state"]["known_entities"]
    me = me_of(observation)
    out = []
    for e in known:
        if e["relation"] != "ally" or not e["position"] or not e.get("state"):
            continue
        short = float(e["state"].get("ammo", 0)) < float(
            (e["capabilities"] or {}).get("max_ammo", 0)
        )
        if short and chebyshev(me["position"], e["position"]) <= 1:
            out.append(e)
    return sorted(out, key=lambda e: e["entity_id"])


def mask(observation: dict[str, Any], objective: list[list[int]] | None) -> list[int]:
    """1 for each action that has a target now, 0 for the rest (wait is always 1)."""
    me = me_of(observation)
    alive = me["status"] == "active" and me["position"] is not None
    attack = alive and bool(in_range(observation))
    supply = (
        alive
        and "supply_range" in (me["capabilities"] or {})
        and bool(hurt_neighbours(observation))
    )
    out = []
    for name in ACTIONS:
        if name == "wait":
            out.append(1)
        elif name.startswith("move_") or name == "advance_objective":
            out.append(int(alive and (name != "advance_objective" or bool(objective))))
        elif name.startswith("attack_"):
            out.append(int(attack))
        else:
            out.append(int(supply))
    return out


def decode(
    index: int, observation: dict[str, Any], objective: list[list[int]] | None
) -> dict[str, Any] | None:
    """The order action `index` means for this unit now, or None (no action)."""
    name = ACTIONS[int(index)]
    me = me_of(observation)
    wait = {
        "action_type": "wait",
        "target": {"entity_id": me["entity_id"]},
        "intent": "training_ground",
    }
    if name == "wait" or me["position"] is None:
        return wait
    x, y = me["position"]
    if name.startswith("move_"):
        dx, dy = DIRECTIONS[name[5:]]
        return {
            "action_type": "move",
            "target": {"location": [x + dx, y + dy]},
            "intent": "training_ground",
        }
    if name == "advance_objective":
        if not objective:
            return wait
        tx, ty = min(objective, key=lambda c: (chebyshev([x, y], c), c))
        step = [x + (tx > x) - (tx < x), y + (ty > y) - (ty < y)]
        return {
            "action_type": "move",
            "target": {"location": step},
            "intent": "training_ground",
        }
    if name.startswith("attack_"):
        targets = in_range(observation)
        if not targets:
            return wait
        if name == "attack_weakest":
            targets = sorted(
                targets,
                key=lambda e: (
                    -HP_ORDER.get(e.get("hp_band") or "intact", 0),
                    chebyshev([x, y], e["position"]),
                    e["entity_id"],
                ),
            )
        return {
            "action_type": "attack",
            "target": {"entity_id": targets[0]["entity_id"]},
            "intent": "training_ground",
        }
    friends = hurt_neighbours(observation)
    if not friends:
        return wait
    return {
        "action_type": "supply",
        "target": {"entity_id": friends[0]["entity_id"]},
        "intent": "training_ground",
    }
