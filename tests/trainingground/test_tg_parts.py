"""Phase 25: the action table, the features and the reward, on worked examples."""

import pytest

from skyvault.trainingground.actions import ACTIONS, decode, mask
from skyvault.trainingground.features import FEATURES, encode
from skyvault.trainingground.reward import (
    DEFAULT_REWARD,
    score,
    side_totals,
    tick_terms,
)


def unit(entity_id, relation, position, status=None, **extra):
    status = status or ("visible" if relation == "enemy" else "active")
    caps = {"attack_range": 2, "max_ammo": 10}
    return {
        "entity_id": entity_id,
        "relation": relation,
        "status": status,
        "position": position,
        "hp_band": extra.get("band"),
        "capabilities": extra.get("caps", caps if relation != "enemy" else None),
        "state": extra.get(
            "state",
            (
                {"hp": 20, "ammo": 5, "morale": 80, "suppression": 0}
                if relation != "enemy"
                else None
            ),
        ),
    }


def observation(*known, time=3):
    return {
        "time": time,
        "viewpoint": {"actor_id": "me"},
        "visible_world_state": {"known_entities": list(known)},
    }


ME = unit("me", "self", [2, 2])


def test_moves_go_one_cell_and_wait_targets_the_unit():
    obs = observation(ME)
    assert decode(ACTIONS.index("move_ne"), obs, None)["target"] == {"location": [3, 1]}
    assert decode(ACTIONS.index("move_sw"), obs, None)["target"] == {"location": [1, 3]}
    assert decode(0, obs, None) == {
        "action_type": "wait",
        "target": {"entity_id": "me"},
        "intent": "training_ground",
    }
    step = decode(ACTIONS.index("advance_objective"), obs, [[6, 0], [2, 9]])
    assert step["target"] == {
        "location": [3, 1]
    }  # the nearer objective cell, diagonally


def test_attacks_need_a_visible_enemy_in_range():
    near = unit("e1", "enemy", [3, 3], band="intact")
    hurt = unit("e2", "enemy", [4, 2], band="critical")
    far = unit("e3", "enemy", [9, 9], band="critical")
    old = unit("e4", "enemy", [2, 3], status="stale", band="critical")
    obs = observation(ME, near, hurt, far, old)
    assert decode(ACTIONS.index("attack_nearest"), obs, None)["target"] == {
        "entity_id": "e1"
    }
    assert decode(ACTIONS.index("attack_weakest"), obs, None)["target"] == {
        "entity_id": "e2"
    }
    allowed = mask(obs, None)
    assert allowed[ACTIONS.index("attack_nearest")] == 1
    assert allowed[ACTIONS.index("advance_objective")] == 0  # no objective
    alone = observation(ME, far, old)
    assert mask(alone, None)[ACTIONS.index("attack_nearest")] == 0
    assert decode(ACTIONS.index("attack_nearest"), alone, None)["action_type"] == "wait"


def test_supply_needs_a_logistics_unit_and_a_short_neighbour():
    carrier = unit(
        "me", "self", [2, 2], caps={"attack_range": 1, "max_ammo": 6, "supply_range": 1}
    )
    short = unit("a1", "ally", [3, 2], state={"hp": 20, "ammo": 2})
    full = unit("a2", "ally", [1, 2], state={"hp": 20, "ammo": 10})
    obs = observation(carrier, short, full)
    assert mask(obs, None)[ACTIONS.index("supply")] == 1
    assert decode(ACTIONS.index("supply"), obs, None)["target"] == {"entity_id": "a1"}
    assert mask(observation(ME, short), None)[ACTIONS.index("supply")] == 0


def test_features_on_a_worked_example():
    enemy = unit("e1", "enemy", [4, 2], band="damaged")
    ally = unit("a1", "ally", [1, 1])
    values = dict(
        zip(
            FEATURES,
            encode(observation(ME, enemy, ally, time=5), 10, 5, [[8, 2]], 20, 40.0),
            strict=True,
        )
    )
    assert values["hp"] == 0.5 and values["ammo"] == 0.5 and values["morale"] == 0.8
    assert values["x"] == pytest.approx(2 / 9) and values["y"] == 0.5
    assert (
        values["has_enemy"] == 1.0
        and values["enemy_dx"] == 0.2
        and values["enemy_in_range"] == 1.0
    )
    assert values["enemy_hurt"] == 0.5 and values["allies_active"] == 0.1
    assert values["objective_dx"] == 0.6 and values["on_objective"] == 0.0
    assert values["time"] == 0.25
    blank = dict(zip(FEATURES, encode(observation(ME), 10, 5, None, 20), strict=True))
    assert blank["has_enemy"] == blank["has_objective"] == 0.0


def entities(own_hp, enemy_hp, positions):
    table = {}
    for i, hp in enumerate(own_hp):
        table[f"r{i}"] = {
            "faction": "RED",
            "position": positions[i],
            "state": {"hp": hp, "status": "active" if hp > 0 else "destroyed"},
        }
    for i, hp in enumerate(enemy_hp):
        table[f"b{i}"] = {
            "faction": "BLUE",
            "position": [9, 9],
            "state": {"hp": hp, "status": "active" if hp > 0 else "destroyed"},
        }
    return table


def test_reward_terms_and_score():
    objective = [[5, 5]]
    before = side_totals(
        entities([30, 30], [30, 20], [[0, 5], [1, 5]]), "RED", objective
    )
    after = side_totals(entities([30, 22], [10, 0], [[2, 5], [3, 5]]), "RED", objective)
    assert before["own_distance"] == 4.5 and after["own_distance"] == 2.5
    terms = tick_terms(before, after, held=0, rejected=1)
    assert terms == {
        "enemy_hp_lost": 40.0,
        "own_hp_lost": 8.0,
        "enemy_destroyed": 1.0,
        "own_destroyed": 0.0,
        "objective_held": 0.0,
        "rejected_order": 1.0,
        "objective_progress": 2.0,
        "mission_achieved": 0.0,
    }
    # 0.02*40 - 0.02*8 + 0.5 - 0.02 + 0.1*2 = 1.32
    assert score(terms, DEFAULT_REWARD) == 1.32
    with pytest.raises(ValueError, match="unknown terms"):
        score(terms, {"weights": {"style": 1.0}})
