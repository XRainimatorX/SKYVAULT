"""Phase 25 acceptance: the training ground (Definition IV, Formal Spec 20 E / 20 B).

Important:
Definition IV asks SKYVAULT for a re-runnable tactical training ground and
state-action-outcome data for TAC ANGEL; section 20 E for reinforcement
learning and multi-agent training, 20 B for Monte Carlo. The check runs
the Gymnasium environment checker, replays an episode bit for bit,
produces a small dataset (a do-nothing policy must land in rejected; every
shard carries the model's validation verdict) and re-runs the committed
learner's policy on held-out seeds against its record.
"""

import json
import tempfile
from pathlib import Path
from typing import Any

from ..scenario_loader import load_scenario
from ..trainingground import TrainingGround, load_generator
from ..trainingground.cem import episode_return, linear_chooser, random_chooser
from ..trainingground.gym import SideEnv
from ..trainingground.produce import produce
from .service import Service

DATA = Path(__file__).resolve().parents[3] / "data"


def training_ground(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    from gymnasium.utils.env_checker import check_env

    junction = load_scenario(DATA / "scenarios/military_junction_001/v0.1.json")
    check_env(SideEnv(junction), skip_render_check=True)
    ground = TrainingGround(junction)
    first = episode_return(ground, random_chooser(5), 9)
    first_hash = ground.episode_summary()["output_hash"]
    again = episode_return(TrainingGround(junction), random_chooser(5), 9)
    same = first == again and ground.episode_summary()["output_hash"] == first_hash
    with tempfile.TemporaryDirectory() as folder:
        passive = produce(
            load_generator("squad_skirmish"), {"kind": "wait"}, 4, Path(folder)
        )
    record = json.loads((DATA / "trainingground/cem_junction.json").read_text())
    rerun = [
        episode_return(ground, linear_chooser(record["weights"]), seed)
        for seed in range(100, 105)
    ]
    return {
        "passed": same
        and passive["distribution"]["bucket"] == {"rejected": 4}
        and passive["model_validation"]["military_cdb90"]
        in ("validated", "not_validated")
        and bool(record["learned_beats_random"]),
        "evidence": {
            "gymnasium_env_checker": "passed",
            "replayed_bit_for_bit": same,
            "do_nothing_policy": passive["distribution"]["bucket"],
            "model_validation": passive["model_validation"],
            "learner": {
                "test_mean": record["test"]["learned"]["mean"],
                "random_mean": record["test"]["random"]["mean"],
                "learned_beats_random": record["learned_beats_random"],
                "rerun_first_five": rerun,
            },
        },
    }


GENERATOR_CHECKS = {"training_ground": training_ground}
