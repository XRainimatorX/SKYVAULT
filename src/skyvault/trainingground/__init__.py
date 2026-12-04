"""The training ground = SKYVAULT as a place a learner practises in (Phase 25).

Important:
Definition IV: TAC ANGEL needs a re-runnable tactical training ground,
stress, consequences and state-action-outcome data; Formal Spec 20 E / B:
reinforcement learning, multi-agent, Monte Carlo. Here:

    env        TrainingGround: reset / step a world, one agent per unit
    gym        SideEnv: one side as a Gymnasium environment
    actions    the fixed action table and its mask
    features   an observation as a vector
    reward     the versioned reward spec
    generator  a world drawn from a generator spec
    produce    episodes in parallel, written as Parquet with provenance
    cem        a baseline learner that needs no deep-learning framework

The learner holds observations and action indices only; the world stays
in the engine.
"""

from .actions import ACTIONS
from .env import TrainingGround
from .features import FEATURES
from .generator import generate, load_generator
from .reward import DEFAULT_REWARD

__all__ = [
    "ACTIONS",
    "DEFAULT_REWARD",
    "FEATURES",
    "TrainingGround",
    "generate",
    "load_generator",
]
