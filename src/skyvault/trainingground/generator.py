"""generate = one world drawn from a generator spec (Phase 25).

Important:
A generator spec says what may vary from episode to episode:

    maps      committed military maps (by spec id, real GIS maps included)
              and procedural ones (size and terrain shares)
    sides     unit count range, unit type weights, doctrines, command
    max_ticks

generate(spec, seed) draws every choice from random.Random(seed), builds a
military scenario spec (the learner's side seizes an objective near the far
edge, the other holds it) and compiles it with the military pack. The
draw — every value chosen — comes back with it, so a dataset can say what
world each episode was played in and the distribution can be measured.
"""

import json
import random
from pathlib import Path
from typing import Any

from ..domains.military.profiles import load_profiles
from ..domains.military.scenario import build_scenario

MILITARY_SPECS = (
    Path(__file__).resolve().parents[3] / "data" / "domains" / "military" / "scenarios"
)
GENERATORS = Path(__file__).resolve().parents[3] / "data" / "trainingground"


def load_generator(name: str) -> dict[str, Any]:
    spec: dict[str, Any] = json.loads(
        (GENERATORS / f"{name}.json").read_text(encoding="utf-8")
    )
    return spec


def _weighted(rng: random.Random, weights: dict[str, float]) -> str:
    names = sorted(weights)
    return rng.choices(names, weights=[float(weights[n]) for n in names])[0]


def _map_rows(
    choice: dict[str, Any], rng: random.Random, symbols: dict[str, str]
) -> list[str]:
    if choice["source"] == "spec":
        spec = json.loads(
            (MILITARY_SPECS / f"{choice['spec']}.json").read_text(encoding="utf-8")
        )
        return list(spec["map"])
    width, height = int(choice["width"]), int(choice["height"])
    rows = []
    for _ in range(height):
        row = ""
        for _ in range(width):
            cell = "."
            for terrain, share in sorted(choice.get("terrain", {}).items()):
                if rng.random() < float(share):
                    cell = symbols[terrain]
            row += cell
        rows.append(row)
    return rows


def generate(spec: dict[str, Any], seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """(scenario, draw): the world this seed draws from the generator spec."""
    profiles = load_profiles()
    terrain = profiles["terrain"]
    symbols = {name: t["symbol"] for name, t in terrain.items()}
    passable = {t["symbol"] for t in terrain.values() if t["move_cost"] is not None}
    rng = random.Random(f"{spec['generator_id']}:{spec['version']}:{seed}")
    choice = spec["maps"][rng.randrange(len(spec["maps"]))]
    rows = _map_rows(choice, rng, symbols)
    width, height = len(rows[0]), len(rows)
    learner, other = spec["learner"], spec["opponent"]
    grid = [list(r) for r in rows]

    def free(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and grid[y][x] in passable

    # the objective: the passable cell nearest the middle of the far (east) quarter
    tx, ty = width - 1 - width // 6, height // 2
    cells = sorted(
        ((x, y) for y in range(height) for x in range(width) if free(x, y)),
        key=lambda c: (max(abs(c[0] - tx), abs(c[1] - ty)), c),
    )
    objective = list(cells[0])
    draw: dict[str, Any] = {
        "generator": f"{spec['generator_id']}@{spec['version']}",
        "seed": seed,
        "map": choice["id"],
        "objective": objective,
    }
    factions: dict[str, Any] = {}
    taken: set[tuple[int, int]] = set()
    for side, near in ((learner, "west"), (other, "objective")):
        rules = spec["sides"][side]
        count = rng.randint(int(rules["units"][0]), int(rules["units"][1]))
        types = [_weighted(rng, rules["types"]) for _ in range(count)]
        doctrine = rng.choice(sorted(rules["doctrines"]))
        command = rng.choice(sorted(rules["command"]))
        if near == "west":
            spots = sorted(
                (c for c in cells if c[0] <= width // 4),
                key=lambda c: (c[0], abs(c[1] - ty), c),
            )
        else:
            spots = cells[1:]
        placed: list[tuple[int, int]] = []
        for spot in spots:
            if len(placed) == count:
                break
            if spot not in taken:
                taken.add(spot)
                placed.append(spot)
        if len(placed) < count:
            raise ValueError(f"{choice['id']}: no room for {count} {side} units")
        mission = (
            {"type": "seize", "objective": [objective], "deadline": spec["max_ticks"]}
            if side == learner
            else {
                "type": "hold",
                "objective": [objective],
                "deadline": spec["max_ticks"],
            }
        )
        factions[side] = {
            "doctrine": doctrine,
            "command": command,
            "mission": mission,
            "groups": [
                {
                    "name": f"Unit {i + 1}",
                    "formation": "line",
                    "anchor": list(spot),
                    "units": [kind],
                }
                for i, (spot, kind) in enumerate(zip(placed, types, strict=True))
            ],
        }
        draw[side] = {
            "units": count,
            "types": sorted(types),
            "doctrine": doctrine,
            "command": command,
        }
    military_spec = {
        "scenario_id": f"tg_{spec['generator_id']}_{seed:06d}",
        "scenario_version": "v0.1",
        "purpose": f"Training ground episode {seed} drawn from {draw['generator']}",
        "max_ticks": int(spec["max_ticks"]),
        "random_seed": seed,
        "map": rows,
        "factions": factions,
    }
    return build_scenario(military_spec, profiles), draw
