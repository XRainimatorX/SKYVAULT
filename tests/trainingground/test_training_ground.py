"""Phase 25: the training ground — reset, step, determinism, what a learner sees."""

import json
import subprocess
import sys
from functools import cache
from pathlib import Path

import pytest

from skyvault.scenario_loader import load_scenario
from skyvault.trainingground import ACTIONS, FEATURES, TrainingGround, load_generator
from skyvault.trainingground.cem import episode_return, random_chooser

REPO = Path(__file__).resolve().parents[2]


@cache
def junction():
    return load_scenario(REPO / "data/scenarios/military_junction_001/v0.1.json")


def play(ground, seed, chooser):
    observations, infos = ground.reset(seed=seed)
    trace = []
    while ground.agents:
        actions = {
            u: chooser(u, observations[u], infos[u]["action_mask"])
            for u in ground.agents
        }
        observations, rewards, terms, truncs, infos = ground.step(actions)
        trace.append((actions, rewards, observations))
    return trace, ground.package


def test_reset_gives_every_unit_of_the_side_an_observation_and_a_mask():
    ground = TrainingGround(junction())
    observations, infos = ground.reset(seed=3)
    assert ground.faction == "RED"
    assert (
        ground.agents
        == ground.possible_agents
        == sorted(
            e["entity_id"] for e in junction()["entities"] if e["faction"] == "RED"
        )
    )
    for unit in ground.agents:
        assert len(observations[unit]) == len(FEATURES)
        assert all(-1.0 <= v <= 1.0 for v in observations[unit])
        assert len(infos[unit]["action_mask"]) == len(ACTIONS)
        assert infos[unit]["action_mask"][0] == 1  # wait is always possible
        raw = infos[unit]["observation"]
        assert (
            raw["observer_id"] == "TAC_ANGEL" and raw["viewpoint"]["actor_id"] == unit
        )


def test_an_episode_ends_with_a_result_package_and_a_summary():
    ground = TrainingGround(junction())
    trace, package = play(ground, 5, random_chooser(1))
    assert package is not None and ground.agents == []
    assert len(trace) == package["final_world_state"]["tick"]
    summary = ground.episode_summary()
    assert summary["output_hash"] == package["reproducibility"]["output_hash"]
    assert summary["reward_spec"] == "team_attrition_objective@1.0"
    with pytest.raises(RuntimeError):
        ground.step({})


def test_the_same_seed_and_actions_reproduce_bit_for_bit():
    first = play(TrainingGround(junction()), 7, random_chooser(2))
    second = play(TrainingGround(junction()), 7, random_chooser(2))
    assert first[0] == second[0]
    assert (
        first[1]["reproducibility"]["output_hash"]
        == second[1]["reproducibility"]["output_hash"]
    )
    other = play(TrainingGround(junction()), 8, random_chooser(2))
    assert (
        other[1]["reproducibility"]["output_hash"]
        != first[1]["reproducibility"]["output_hash"]
    )


SCRIPT = """
import json, sys
sys.path.insert(0, {src!r})
from skyvault.scenario_loader import load_scenario
from skyvault.trainingground import TrainingGround
from skyvault.trainingground.cem import episode_return, random_chooser
ground = TrainingGround(load_scenario({path!r}))
total = episode_return(ground, random_chooser(4), 11)
print(json.dumps([total, ground.package["reproducibility"]["output_hash"]]))
"""


def test_an_episode_is_the_same_under_another_hash_seed():
    script = SCRIPT.format(
        src=str(REPO / "src"),
        path=str(REPO / "data/scenarios/military_junction_001/v0.1.json"),
    )
    found = {
        json.dumps(
            json.loads(
                subprocess.run(
                    [sys.executable, "-c", script],
                    capture_output=True,
                    text=True,
                    check=True,
                    env={"PYTHONHASHSEED": seed, "PATH": "/usr/bin:/bin"},
                ).stdout
            )
        )
        for seed in ("1", "2")
    }
    assert len(found) == 1


def test_the_learners_decisions_are_the_engines_decisions():
    ground = TrainingGround(junction())
    observations, infos = ground.reset(seed=2)
    unit = ground.agents[0]
    # advance toward the objective is always offered here and becomes a move
    _, _, _, _, infos = ground.step(
        {u: ACTIONS.index("advance_objective") for u in ground.agents}
    )
    order = infos[unit]["order"]
    assert order["action_type"] == "move"
    decided = infos[unit]["decided_on"]
    assert decided["viewpoint"]["actor_id"] == unit and decided["time"] == 1
    selected = [
        e
        for e in ground.engine.world.event_memory
        if e.event_type == "ACTION_SELECTED" and e.actor_id == unit
    ]
    assert selected and selected[0].system_id == "TRAINING_GROUND"


def test_what_a_learner_gets_is_plain_data():
    ground = TrainingGround(junction())
    observations, infos = ground.reset(seed=1)
    _, rewards, terms, truncs, infos = ground.step({u: 0 for u in ground.agents})
    for value in (observations, rewards, terms, truncs, infos):
        json.dumps(value)  # nothing but numbers, strings, lists and dicts


def test_bad_actions_are_refused():
    ground = TrainingGround(junction())
    ground.reset(seed=1)
    with pytest.raises(ValueError, match="not in the table"):
        ground.step({ground.agents[0]: len(ACTIONS)})
    with pytest.raises(ValueError, match="no live agents"):
        ground.step({"blue_01": 0})


def test_a_generator_draws_different_worlds_and_says_which():
    ground = TrainingGround(load_generator("squad_skirmish"))
    draws = []
    for seed in range(12):
        ground.reset(seed=seed)
        draws.append(ground.draw)
    assert len({d["map"] for d in draws}) > 3
    assert len({d["RED"]["units"] for d in draws}) > 1
    assert all(d["generator"] == "squad_skirmish@1.0" for d in draws)
    ground.reset(seed=4)
    again = ground.draw
    assert again == draws[4]


def test_waiting_scores_nothing_and_the_side_shares_one_reward():
    ground = TrainingGround(junction())
    assert episode_return(ground, lambda u, f, m: 0, 3) == 0.0
    observations, infos = ground.reset(seed=3)
    _, rewards, *_ = ground.step(
        {u: ACTIONS.index("advance_objective") for u in ground.agents}
    )
    assert len(set(rewards.values())) == 1
