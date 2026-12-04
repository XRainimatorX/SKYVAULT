"""produce = many episodes in parallel, written as a dataset with provenance.

Important:
Each worker plays whole episodes: the generator draws the world, a chooser
picks the learner side's actions (random, the learned linear policy, or
always wait), the engine runs it. Every decision becomes a transition
(features, mask, action, reward, next features, done) tagged with its
episode; every episode gets the Phase 18 score-gaming labels and its
bucket (clean / risky / rejected), so a passive or degenerate episode
never reaches the clean shard. Shards are Parquet; the manifest names the
generator, the reward spec, the policy, the counts per bucket and draw
dimension, the section 11.3 provenance of the worlds, and the historical
validation verdict of the model that produced them.
"""

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from .. import __version__
from ..training.filter import bucket_of
from ..training.labels import run_labels
from .cem import linear_chooser, random_chooser
from .env import TrainingGround
from .reward import DEFAULT_REWARD

VALIDATION = Path(__file__).resolve().parents[3] / "data" / "validation" / "report.json"


def chooser_for(policy: dict[str, Any], episode: int) -> Any:
    kind = policy["kind"]
    if kind == "random":
        return random_chooser(int(policy.get("seed", 0)) * 1_000_003 + episode)
    if kind == "linear":
        return linear_chooser(list(policy["weights"]))
    if kind == "wait":
        return lambda unit, features, mask: 0
    raise ValueError(f"unknown policy kind {kind!r}")


def play(
    job: tuple[dict[str, Any], dict[str, Any], dict[str, Any], int],
) -> dict[str, Any]:
    """One episode: {episode, transitions, labels, bucket, reason, summary}."""
    generator, policy, reward, episode = job
    ground = TrainingGround(generator, reward=reward)
    choose = chooser_for(policy, episode)
    observations, infos = ground.reset(seed=episode)
    transitions = []
    tick = 0
    while ground.agents:
        actions = {
            u: choose(u, observations[u], infos[u]["action_mask"])
            for u in ground.agents
        }
        before, masks = observations, {u: infos[u]["action_mask"] for u in actions}
        observations, rewards, terminations, truncations, infos = ground.step(actions)
        for unit, action in sorted(actions.items()):
            transitions.append(
                {
                    "episode": episode,
                    "tick": tick,
                    "unit": unit,
                    "features": before[unit],
                    "mask": masks[unit],
                    "action": action,
                    "reward": rewards[unit],
                    "next_features": observations[unit],
                    "terminated": terminations[unit],
                    "truncated": truncations[unit],
                }
            )
        tick += 1
    package = ground.package
    if package is None:
        raise RuntimeError("the episode did not end")
    labels = run_labels(package, ground.scenario)
    bucket, reason = bucket_of(package, labels)
    return {
        "episode": episode,
        "transitions": transitions,
        "labels": labels,
        "bucket": bucket,
        "reason": reason,
        "summary": ground.episode_summary(),
    }


def verdicts() -> dict[str, str]:
    report = json.loads(VALIDATION.read_text(encoding="utf-8"))
    return {name: case["verdict"] for name, case in sorted(report["cases"].items())}


def produce(
    generator: dict[str, Any],
    policy: dict[str, Any],
    episodes: int,
    out: Path,
    workers: int = 1,
    reward: dict[str, Any] | None = None,
    shard_size: int = 1000,
) -> dict[str, Any]:
    """Play episodes 0 .. episodes-1, write the shards and manifest.json; return it."""
    reward = reward or DEFAULT_REWARD
    jobs = [(generator, policy, reward, e) for e in range(episodes)]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            played = list(pool.map(play, jobs, chunksize=8))
    else:
        played = [play(job) for job in jobs]
    out.mkdir(parents=True, exist_ok=True)
    shards: dict[str, list[str]] = {"clean": [], "risky": [], "rejected": []}
    for bucket in shards:
        rows = [t for p in played if p["bucket"] == bucket for t in p["transitions"]]
        for start in range(0, len(rows), shard_size * 25):
            name = f"{bucket}-{start // (shard_size * 25):05d}.parquet"
            pq.write_table(
                pa.Table.from_pylist(rows[start : start + shard_size * 25]),
                out / name,
                compression="zstd",
            )
            shards[bucket].append(name)
    episodes_table = [
        {
            "episode": p["episode"],
            "bucket": p["bucket"],
            "reason": p["reason"],
            **{k: v for k, v in p["summary"].items() if k != "draw"},
            "draw": json.dumps(p["summary"]["draw"], sort_keys=True),
        }
        for p in played
    ]
    pq.write_table(pa.Table.from_pylist(episodes_table), out / "episodes.parquet")
    draws = [p["summary"]["draw"] for p in played]
    distribution = {
        "map": dict(sorted(Counter(d["map"] for d in draws).items())),
        "learner_units": dict(
            sorted(
                Counter(str(d[generator["learner"]]["units"]) for d in draws).items()
            )
        ),
        "opponent_units": dict(
            sorted(
                Counter(str(d[generator["opponent"]]["units"]) for d in draws).items()
            )
        ),
        "opponent_doctrine": dict(
            sorted(Counter(d[generator["opponent"]]["doctrine"] for d in draws).items())
        ),
        "result": dict(sorted(Counter(p["summary"]["result"] for p in played).items())),
        "bucket": dict(sorted(Counter(p["bucket"] for p in played).items())),
    }
    labels = Counter(
        label for p in played for label, on in p["labels"]["labels"].items() if on
    )
    distribution["success_type"] = dict(
        sorted(Counter(p["labels"]["success_type"] for p in played).items())
    )
    manifest = {
        "dataset": f"training_ground/{generator['generator_id']}",
        "runtime_version": __version__,
        "generator": f"{generator['generator_id']}@{generator['version']}",
        "reward_spec": reward,
        "policy": {k: (len(v) if k == "weights" else v) for k, v in policy.items()},
        "episodes": episodes,
        "transitions": sum(len(p["transitions"]) for p in played),
        "shards": shards,
        "distribution": distribution,
        "labels": dict(sorted(labels.items())),
        "model_validation": verdicts(),
        "data_provenance": {
            "sources": [
                {
                    "source_id": "skyvault_military_pack",
                    "source_type": "manual_input",
                    "confidence": 0.5,
                    "version": __version__,
                    "modified_by": "trainingground.produce",
                },
            ],
            "reliability_notes": [
                "transitions are simulated, not observed; the military model is "
                + verdicts().get("military_cdb90", "unknown")
                + " against CDB90 (data/validation/report.json)",
            ],
            "missing_data": ["no real engagement data behind the opponent's behaviour"],
        },
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest
