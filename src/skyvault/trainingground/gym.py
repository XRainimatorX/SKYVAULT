"""SideEnv = one side of the training ground as a Gymnasium environment.

Important:
Gymnasium wants fixed spaces, so the side's units are fixed at reset for a
fixed scenario (a generator changes the unit count between episodes; give
SideEnv a scenario, or a generator whose sides have a fixed count). The
observation stacks each unit's FEATURES (a destroyed unit's are zeros);
the action is one index per unit (MultiDiscrete), ignored for a destroyed
unit; the reward is the side's shared reward.
"""

from typing import Any

import gymnasium
import numpy as np
from gymnasium import spaces

from .actions import ACTIONS
from .env import TrainingGround
from .features import FEATURES


class SideEnv(gymnasium.Env):
    metadata = {"render_modes": []}

    def __init__(
        self,
        source: dict[str, Any],
        faction: str | None = None,
        reward: dict[str, Any] | None = None,
    ):
        self.ground = TrainingGround(source, faction, reward)
        self.ground.reset(seed=0)
        self.units = list(self.ground.possible_agents)
        n = len(self.units)
        self.observation_space = spaces.Box(
            -1.0, 1.0, shape=(n * len(FEATURES),), dtype=np.float32
        )
        self.action_space = spaces.MultiDiscrete([len(ACTIONS)] * n)

    def _stack(self, observations: dict[str, list[float]]) -> np.ndarray:
        rows = [observations.get(u, [0.0] * len(FEATURES)) for u in self.units]
        return np.clip(np.asarray(rows, dtype=np.float32).reshape(-1), -1.0, 1.0)

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        observations, infos = self.ground.reset(seed=seed, options=options)
        if list(self.ground.possible_agents) != self.units:
            raise ValueError("the world's units changed; SideEnv needs a fixed side")
        alive = set(self.ground.agents)
        observations = {u: v for u, v in observations.items() if u in alive}
        return self._stack(observations), {
            "units": self.units,
            "masks": {u: infos[u]["action_mask"] for u in self.units},
        }

    def step(self, action: Any):
        chosen = {
            u: int(a)
            for u, a in zip(self.units, list(action), strict=True)
            if u in self.ground.agents
        }
        observations, rewards, terminations, truncations, infos = self.ground.step(
            chosen
        )
        alive = set(self.ground.agents)
        observations = {u: v for u, v in observations.items() if u in alive}
        reward = float(next(iter(rewards.values()))) if rewards else 0.0
        done = not alive
        terminated = (
            done and any(terminations.values()) and not any(truncations.values())
        )
        truncated = done and not terminated
        info = {"terms": next(iter(infos.values()))["reward_terms"] if infos else {}}
        if done and self.ground.package is not None:
            info["episode"] = self.ground.episode_summary()
        return self._stack(observations), reward, terminated, truncated, info
