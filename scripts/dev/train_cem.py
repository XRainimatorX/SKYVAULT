"""Train the baseline learner and record whether it learned (Phase 25).

    python3 scripts/dev/train_cem.py [--out data/trainingground/cem_junction.json]

Cross-entropy method on military_junction_001 (RED), training seeds 1-4,
then every policy on the held-out seeds 100-149. The standard registered in
issue #41: the learned policy's mean return minus the random policy's is
more than twice the sum of their standard errors. The baseline policy (the
military pack's own) is run on RED for the same seeds and reported, not
judged.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault.engine import SkyVaultEngine  # noqa: E402
from skyvault.scenario_loader import load_scenario  # noqa: E402
from skyvault.trainingground import TrainingGround  # noqa: E402
from skyvault.trainingground.cem import (  # noqa: E402
    cem,
    episode_return,
    linear_chooser,
    random_chooser,
)
from skyvault.trainingground.reward import (
    DEFAULT_REWARD,
    score,
    side_totals,
)  # noqa: E402

SCENARIO = "data/scenarios/military_junction_001/v0.1.json"
TRAIN, TEST = [1, 2, 3, 4], list(range(100, 150))


def stats(values: list[float]) -> dict:
    n = len(values)
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else 0.0
    return {"mean": round(mean, 6), "se": round(sd / math.sqrt(n), 6), "n": n}


def baseline_returns(scenario: dict) -> list[float]:
    """The military pack's own policy on RED, scored with the same reward."""
    import copy

    from skyvault.domains.military.mission import mission_outcome
    from skyvault.runtime import rebuild_world  # noqa: F401  (documents the source)

    out = []
    for seed in TEST:
        run = copy.deepcopy(scenario)
        run["runtime"]["random_seed"] = seed
        package = SkyVaultEngine(run).run()
        objective = run["world_contract"]["rule_set"]["military"]["factions"]["RED"][
            "mission"
        ]["objective"]
        start = side_totals(
            package["initial_world_state"]["entities"], "RED", objective
        )
        end = side_totals(package["final_world_state"]["entities"], "RED", objective)
        terms = {
            "enemy_hp_lost": start["enemy_hp"] - end["enemy_hp"],
            "own_hp_lost": start["own_hp"] - end["own_hp"],
            "enemy_destroyed": start["enemy_alive"] - end["enemy_alive"],
            "own_destroyed": start["own_alive"] - end["own_alive"],
            # per-tick holding is not recoverable from two snapshots
            "objective_held": 0.0,
            "rejected_order": 0.0,
            "objective_progress": (
                start["own_distance"] - end["own_distance"] if end["own_alive"] else 0.0
            ),
            "mission_achieved": float(mission_outcome(package, run)["RED"]["achieved"]),
        }
        out.append(score(terms, DEFAULT_REWARD))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out", type=Path, default=REPO_ROOT / "data/trainingground/cem_junction.json"
    )
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--population", type=int, default=16)
    args = parser.parse_args()
    scenario = load_scenario(REPO_ROOT / SCENARIO)
    ground = TrainingGround(scenario)
    started = time.time()
    learned = cem(
        ground, TRAIN, iterations=args.iterations, population=args.population, seed=0
    )
    policies = {
        "learned": [
            episode_return(ground, linear_chooser(learned["weights"]), s) for s in TEST
        ],
        "random": [episode_return(ground, random_chooser(7 * s), s) for s in TEST],
        "wait": [episode_return(ground, lambda u, f, m: 0, s) for s in TEST],
    }
    results = {name: stats(values) for name, values in policies.items()}
    results["baseline_policy"] = stats(baseline_returns(scenario))
    gap = results["learned"]["mean"] - results["random"]["mean"]
    bar = 2 * (results["learned"]["se"] + results["random"]["se"])
    record = {
        "scenario": "military_junction_001/v0.1",
        "faction": "RED",
        "reward_spec": f"{DEFAULT_REWARD['reward_id']}@{DEFAULT_REWARD['version']}",
        "train_seeds": TRAIN,
        "test_seeds": [TEST[0], TEST[-1]],
        "cem": {"iterations": args.iterations, "population": args.population, "seed": 0,
                "history": learned["history"]},  # fmt: skip
        "weights": learned["weights"],
        "test": results,
        "standard": "learned.mean - random.mean > 2 x (learned.se + random.se)"
        " (issue #41)",
        "gap": round(gap, 6),
        "bar": round(bar, 6),
        "learned_beats_random": gap > bar,
        "note": "baseline_policy is the military pack's own policy on RED; its "
        "objective_held term is 0 (not recoverable from the start and end "
        "snapshots), so it is a comparison, not a judgement",
        "seconds": round(time.time() - started, 1),
    }
    args.out.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: record[k]
                for k in ("test", "gap", "bar", "learned_beats_random", "seconds")
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
