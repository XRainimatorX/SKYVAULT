"""CDB90 battles replayed in the military pack (criteria case military_cdb90).

Important:
The harness is data: criteria.json writes the map size, unit count, terrain
mix, posture and both definitions of who won. engagement_spec turns one
battle into a military scenario spec under it; replay runs the spec on
several seeds and reads the outcome and the exchange ratio. Nothing here
chooses a parameter: calibration passes a profiles file that differs only
in the parameters criteria.json allows.
"""

import copy
import math
import random
from typing import Any

from ..domains.military.mission import mission_outcome
from ..domains.military.scenario import build_scenario
from ..engine import SkyVaultEngine

ATTACKER, DEFENDER = "ATTACKER", "DEFENDER"


def usable(battle: dict[str, str]) -> bool:
    """The criteria's selection: strengths and casualties positive, a known result."""
    try:
        values = [
            float(battle[k])
            for k in ("attacker_str", "defender_str", "attacker_cas", "defender_cas")
        ]
    except (KeyError, ValueError):
        return False
    return all(v > 0 for v in values) and battle.get("wina") in ("1", "0", "-1")


def in_split(battle: dict[str, str], split: str) -> bool:
    """test: isqno divisible by 3; train: the rest (criteria.json split)."""
    test = int(battle["isqno"]) % 3 == 0
    return test if split == "test" else not test


def force_ratio(battle: dict[str, str]) -> float:
    return float(battle["attacker_str"]) / float(battle["defender_str"])


def unit_counts(ratio: float, units: int) -> tuple[int, int]:
    """(attacker, defender) units at the historical force ratio (criteria scaling)."""
    defender = int(min(10, max(2, round(units / (1 + ratio)))))
    attacker = int(min(16, max(1, round(defender * ratio))))
    return attacker, defender


# the defender's cells around the two objective cells, nearest first
DEFENDER_CELLS = [
    (15, 5), (15, 6), (14, 4), (14, 7), (16, 3),
    (16, 8), (14, 5), (14, 6), (16, 5), (16, 6),
]  # fmt: skip
OBJECTIVE = [[15, 5], [15, 6]]


def engagement_spec(
    battle: dict[str, str], harness: dict[str, Any], profiles: dict[str, Any], seed: int
) -> dict[str, Any]:
    """
    The military scenario spec for one battle.

    The map is open ground with the battle's terrain mixed in at the
    criteria's shares (drawn from a generator seeded by isqno, so a battle
    always gets the same map); the defenders stand on cells of their
    posture's cover around the objective, the attackers come from the west.
    """
    width, height = int(harness["width"]), int(harness["height"])
    symbol = {name: t["symbol"] for name, t in profiles["terrain"].items()}
    rng = random.Random(int(battle["isqno"]))
    grid = [["."] * width for _ in range(height)]
    mix: dict[str, float] = {}
    for column in ("terra1", "terra2", "terra3"):
        mix.update(harness["terrain"].get(column, {}).get(battle.get(column, ""), {}))
    for y in range(height):
        for x in range(3, width):
            for terrain, share in sorted(mix.items()):
                if rng.random() < float(share):
                    grid[y][x] = symbol[terrain]
    ratio = force_ratio(battle)
    attackers, defenders = unit_counts(ratio, int(harness["units"]))
    cover = harness["posture_cover"].get(battle.get("post1", ""), "open")
    cells = DEFENDER_CELLS[:defenders]
    for x, y in cells:
        grid[y][x] = symbol[cover]
    for y in range(height):  # the attackers' start columns stay passable
        for x in range(0, 3):
            grid[y][x] = "."

    attacker_types = harness["attacker"]["units"]
    groups, left, index = [], attackers, 0
    while left > 0:
        size = min(6, left)
        groups.append(
            {
                "name": f"Wave {index + 1}",
                "formation": "column",
                "anchor": [index % 2, 0 if index < 2 else 6],
                "units": [attacker_types[i % len(attacker_types)] for i in range(size)],
            }
        )
        left -= size
        index += 1
    defender_types = harness["defender"]["units"]
    holds = [
        {
            "name": f"Post {i + 1}",
            "formation": "line",
            "anchor": [x, y],
            "units": [defender_types[i % len(defender_types)]],
        }
        for i, (x, y) in enumerate(cells)
    ]
    ticks = int(harness["max_ticks"])
    return {
        "scenario_id": f"cdb90_{int(battle['isqno']):03d}",
        "scenario_version": "v0.1",
        "purpose": f"CDB90 battle {battle['isqno']}: {battle['name']}",
        "max_ticks": ticks,
        "random_seed": seed,
        "map": ["".join(row) for row in grid],
        "factions": {
            ATTACKER: {
                "doctrine": harness["attacker"]["doctrine"],
                "command": harness["attacker"]["command"],
                "mission": {"type": "seize", "objective": OBJECTIVE, "deadline": ticks},
                "groups": groups,
            },
            DEFENDER: {
                "doctrine": harness["defender"]["doctrine"],
                "command": harness["defender"]["command"],
                "mission": {"type": "hold", "objective": OBJECTIVE, "deadline": ticks},
                "groups": holds,
            },
        },
    }


def judge(package: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    """{attacker_win, attacker_lost, defender_lost} of one run (as the criteria say)."""
    start = {e["entity_id"]: e for e in scenario["entities"]}
    final = package["final_world_state"]["entities"]
    hp = {ATTACKER: [0, 0], DEFENDER: [0, 0]}  # [start, left]
    for entity_id, entity in start.items():
        before = int(entity["state"]["hp"])
        after = max(0, int(final[entity_id]["state"].get("hp", 0)))
        hp[entity["faction"]][0] += before
        hp[entity["faction"]][1] += after
    seized = mission_outcome(package, scenario)[ATTACKER]["achieved"]
    share = {side: left / start for side, (start, left) in hp.items()}
    return {
        "attacker_win": bool(seized or share[DEFENDER] < share[ATTACKER]),
        "attacker_lost": hp[ATTACKER][0] - hp[ATTACKER][1],
        "defender_lost": hp[DEFENDER][0] - hp[DEFENDER][1],
    }


def replay(
    battle: dict[str, str],
    harness: dict[str, Any],
    profiles: dict[str, Any],
    seeds: list[int],
) -> dict[str, Any]:
    """
    {isqno, force_ratio, p_win, exchange_ratio, historical_win,
    historical_exchange_ratio}: the battle run once per seed.
    """
    wins, logs = [], []
    for seed in seeds:
        scenario = build_scenario(
            engagement_spec(battle, harness, profiles, seed), profiles
        )
        package = SkyVaultEngine(copy.deepcopy(scenario)).run()
        result = judge(package, scenario)
        wins.append(result["attacker_win"])
        logs.append(
            math.log((result["attacker_lost"] + 1) / (result["defender_lost"] + 1))
        )
    return {
        "isqno": int(battle["isqno"]),
        "force_ratio": round(force_ratio(battle), 6),
        "p_win": round(sum(wins) / len(wins), 6),
        "exchange_ratio": round(math.exp(sum(logs) / len(logs)), 6),
        "historical_win": battle["wina"] == "1",
        "historical_exchange_ratio": round(
            float(battle["attacker_cas"]) / float(battle["defender_cas"]), 6
        ),
    }
