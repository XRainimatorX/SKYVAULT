"""Phase 25: the Gymnasium face, the action table, the learner and the dataset."""

import json
from collections import Counter
from functools import cache
from pathlib import Path

import pyarrow.parquet as pq
from gymnasium.utils.env_checker import check_env

from skyvault.scenario_loader import load_scenario
from skyvault.trainingground import ACTIONS, TrainingGround, load_generator
from skyvault.trainingground.cem import cem, linear_chooser, mean_return, random_chooser
from skyvault.trainingground.gym import SideEnv
from skyvault.trainingground.produce import produce

REPO = Path(__file__).resolve().parents[2]


@cache
def junction():
    return load_scenario(REPO / "data/scenarios/military_junction_001/v0.1.json")


def test_one_side_passes_the_gymnasium_env_checker():
    env = SideEnv(junction())
    check_env(env, skip_render_check=True)
    assert env.action_space.nvec.tolist() == [len(ACTIONS)] * len(env.units)
    observation, info = env.reset(seed=4)
    assert observation.shape == env.observation_space.shape
    done, total = False, 0.0
    while not done:
        observation, reward, terminated, truncated, info = env.step(
            env.action_space.sample()
        )
        total += reward
        done = terminated or truncated
    assert info["episode"]["result"]


def test_every_action_happens_in_real_episodes():
    """Each index becomes its order, and the engine acts on it (or says why not)."""
    ground = TrainingGround(load_generator("squad_skirmish"))
    orders, events = Counter(), Counter()
    for seed in range(40):
        observations, infos = ground.reset(seed=seed)
        chooser = random_chooser(seed)
        while ground.agents:
            actions = {
                u: chooser(u, observations[u], infos[u]["action_mask"])
                for u in ground.agents
            }
            observations, _, _, _, infos = ground.step(actions)
            for unit, index in actions.items():
                order = infos[unit]["order"]
                if order is not None:
                    orders[(ACTIONS[index], order["action_type"])] += 1
        for event in ground.engine.world.event_memory:
            if event.system_id == "TRAINING_GROUND":
                events[event.event_type] += 1
    names = {name for name, _ in orders}
    assert names == set(ACTIONS), set(ACTIONS) - names
    for name, kind in orders:
        expected = {"wait": "wait", "supply": "supply", "advance_objective": "move"}
        if name.startswith("move_"):
            assert kind == "move"
        elif name.startswith("attack_"):
            assert kind == "attack"
        else:
            assert kind in (expected[name], "wait")
    assert events["MOVE"] and events["WAIT"] and (events["ATTACK"] + events["MISS"])
    assert events[
        "ACTION_REJECTED"
    ]  # a move into a wall or a friend is refused, not a crash


def test_cem_reproduces_and_its_policy_is_a_policy():
    ground = TrainingGround(junction())
    first = cem(ground, [1], iterations=2, population=4, seed=3)
    second = cem(ground, [1], iterations=2, population=4, seed=3)
    assert first == second
    assert len(first["history"]) == 2
    assert (
        mean_return(ground, linear_chooser(first["weights"]), [1])
        >= first["history"][-1]["elite_mean"] - 10
    )


def test_produce_writes_shards_with_provenance_and_the_models_verdict(tmp_path):
    generator = load_generator("squad_skirmish")
    manifest = produce(generator, {"kind": "random", "seed": 1}, 12, tmp_path / "a")
    again = produce(generator, {"kind": "random", "seed": 1}, 12, tmp_path / "b")
    assert manifest == again
    assert manifest["model_validation"]["military_cdb90"] == "not_validated"
    assert "not_validated" in manifest["data_provenance"]["reliability_notes"][0]
    assert manifest["reward_spec"]["version"] == "1.0"
    episodes = pq.read_table(tmp_path / "a" / "episodes.parquet").to_pylist()
    assert len(episodes) == 12
    buckets = {e["episode"]: e["bucket"] for e in episodes}
    total = 0
    for bucket, names in manifest["shards"].items():
        for name in names:
            rows = pq.read_table(tmp_path / "a" / name).to_pylist()
            assert {buckets[r["episode"]] for r in rows} == {bucket}
            assert pq.read_table(tmp_path / "b" / name).to_pylist() == rows
            total += len(rows)
    assert total == manifest["transitions"]
    assert sum(manifest["distribution"]["map"].values()) == 12
    json.dumps(manifest)


def test_a_passive_policy_is_caught_by_the_score_gaming_labels(tmp_path):
    manifest = produce(load_generator("squad_skirmish"), {"kind": "wait"}, 6, tmp_path)
    assert manifest["distribution"]["success_type"] == {"failure": 6}
    # every do-nothing episode is labelled score gaming and kept out of clean
    assert manifest["labels"] == {"inaction_gaming_label": 6}
    assert manifest["distribution"]["bucket"] == {"rejected": 6}
    assert manifest["shards"]["clean"] == []
