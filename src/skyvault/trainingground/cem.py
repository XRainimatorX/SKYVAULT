"""A baseline learner with no deep-learning framework: cross-entropy method.

Important:
The policy is linear: each unit scores every action as weights · features
(+ bias), masked actions are never chosen, the best score wins. CEM keeps a
Gaussian over the weights, samples a population, runs each sample on the
same training seeds, keeps the best (elite) share and refits. Everything is
drawn from one seeded generator, so a run of cem reproduces.
"""

import random
from typing import Any

from .actions import ACTIONS
from .env import TrainingGround
from .features import FEATURES

SIZE = len(ACTIONS) * (len(FEATURES) + 1)


def act(weights: list[float], features: list[float], mask: list[int]) -> int:
    """The highest-scoring action the mask allows (ties: the lowest index)."""
    width = len(FEATURES) + 1
    best, chosen = None, 0
    for action in range(len(ACTIONS)):
        if not mask[action]:
            continue
        row = weights[action * width : (action + 1) * width]
        value = row[-1] + sum(w * f for w, f in zip(row, features, strict=False))
        if best is None or value > best:
            best, chosen = value, action
    return chosen


def episode_return(ground: TrainingGround, chooser: Any, seed: int) -> float:
    """The side's total reward over one episode, with chooser(unit, features, mask)."""
    observations, infos = ground.reset(seed=seed)
    total = 0.0
    while ground.agents:
        actions = {
            u: chooser(u, observations[u], infos[u]["action_mask"])
            for u in ground.agents
        }
        observations, rewards, _, _, infos = ground.step(actions)
        total += float(next(iter(rewards.values()))) if rewards else 0.0
    return round(total, 6)


def mean_return(ground: TrainingGround, chooser: Any, seeds: list[int]) -> float:
    return round(sum(episode_return(ground, chooser, s) for s in seeds) / len(seeds), 6)


def random_chooser(seed: int) -> Any:
    rng = random.Random(seed)

    def choose(unit: str, features: list[float], mask: list[int]) -> int:
        return rng.choice([i for i, ok in enumerate(mask) if ok])

    return choose


def linear_chooser(weights: list[float]) -> Any:
    def choose(unit: str, features: list[float], mask: list[int]) -> int:
        return act(weights, features, mask)

    return choose


def cem(
    ground: TrainingGround,
    seeds: list[int],
    iterations: int = 10,
    population: int = 24,
    elite: float = 0.25,
    seed: int = 0,
    sigma: float = 1.0,
) -> dict[str, Any]:
    """{weights, history}: history holds each generation's best and mean return."""
    rng = random.Random(f"cem:{seed}")
    mean, std = [0.0] * SIZE, [sigma] * SIZE
    keep = max(2, int(population * elite))
    history = []
    for generation in range(iterations):
        samples = [
            [rng.gauss(m, s) for m, s in zip(mean, std, strict=True)]
            for _ in range(population)
        ]
        scored = sorted(
            (
                (mean_return(ground, linear_chooser(w), seeds), i, w)
                for i, w in enumerate(samples)
            ),
            key=lambda t: (-t[0], t[1]),
        )
        best = [w for _, _, w in scored[:keep]]
        mean = [sum(col) / keep for col in zip(*best, strict=True)]
        std = [
            max(0.05, (sum((x - m) ** 2 for x in col) / keep) ** 0.5)
            for col, m in zip(zip(*best, strict=True), mean, strict=True)
        ]
        history.append(
            {
                "generation": generation,
                "best": scored[0][0],
                "elite_mean": round(sum(r for r, _, _ in scored[:keep]) / keep, 6),
            }
        )
    return {"weights": [round(w, 6) for w in mean], "history": history}
