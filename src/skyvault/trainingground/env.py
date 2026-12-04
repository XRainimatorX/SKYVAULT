"""TrainingGround = a SKYVAULT world a learner can reset and step (Phase 25).

Important:
PettingZoo's parallel API in shape: every controlled unit is an agent;
reset(seed) builds the world (from a generator spec, or a fixed scenario
with that seed), step({unit: action index}) runs one tick and returns each
unit's next observation vector, the side's shared reward, and whether the
unit (terminated: destroyed) or the episode (truncated: out of time, or
terminated: one side gone) has ended. The learner never holds the world:
it sees the TAC_ANGEL observation (fog of war, Phase 5), as a vector, with
the raw observation and an action mask in its info. Observations are
taken at the start of each tick, the way the engine would show them to
the first unit to decide; the engine's own decision-time observation of
each unit is in the next step's info as "decided_on".
"""

import copy
from typing import Any

from ..domains.military.mission import mission_outcome
from ..engine import SkyVaultEngine
from ..observation import context_for, load_observer_profile, observe
from ..policies import register_policy
from .actions import ACTIONS, mask
from .features import FEATURES, encode
from .generator import generate
from .learner import LearnerSeat
from .reward import DEFAULT_REWARD, score, side_totals, tick_terms

SEAT = "training_ground_seat"
_PENDING: list[LearnerSeat] = []


def _seat_factory(rng: Any, params: Any) -> LearnerSeat:
    """The registry builds the seat; the ground that asked for it takes it back."""
    seat = LearnerSeat()
    _PENDING.append(seat)
    return seat


register_policy(SEAT, _seat_factory)


class TrainingGround:
    """One side of a military world under a learner's control."""

    metadata = {"name": "skyvault_training_ground_v1"}

    def __init__(
        self,
        source: dict[str, Any],
        faction: str | None = None,
        reward: dict[str, Any] | None = None,
    ):
        """
        source is a compiled scenario, or a generator spec (generator.py) when
        it has "generator_id". faction defaults to the scenario's first
        faction (the generator's "learner" side).
        """
        self.source = source
        self.is_generator = "generator_id" in source
        self.reward_spec = copy.deepcopy(reward or DEFAULT_REWARD)
        self.faction = faction or (source["learner"] if self.is_generator else None)
        self.side = ""  # the faction actually controlled, set by reset
        self.profile = load_observer_profile("TAC_ANGEL")
        self.engine: SkyVaultEngine | None = None
        self.package: dict[str, Any] | None = None
        self.draw: dict[str, Any] = {}
        self.agents: list[str] = []
        self.possible_agents: list[str] = []

    # ── the episode ─────────────────────────────────────────────────────────
    def reset(
        self, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[dict[str, list[float]], dict[str, dict[str, Any]]]:
        seed = 0 if seed is None else int(seed)
        if self.is_generator:
            scenario, self.draw = generate(self.source, seed)
        else:
            scenario = copy.deepcopy(self.source)
            scenario["runtime"]["random_seed"] = seed
            self.draw = {"scenario": scenario["scenario_id"], "seed": seed}
        factions = scenario["world_contract"]["rule_set"]["military"]["factions"]
        self.faction = self.faction or next(iter(factions))
        if self.faction not in factions:
            raise ValueError(f"no faction {self.faction!r} in the world")
        self.side = str(self.faction)
        scenario["runtime"]["participants"] = [
            {
                "participant_id": "learner",
                "policy": {"name": SEAT},
                "controls": {"factions": [self.side]},
            }
        ]
        self.scenario = scenario
        self.engine = SkyVaultEngine(scenario)
        self.seat = _PENDING.pop()
        self.objective = [
            list(c) for c in factions[self.side]["mission"].get("objective", [])
        ] or None
        self.seat.objective = self.objective
        space = scenario["world_contract"]["space_model"]
        self.width, self.height = int(space["width"]), int(space["height"])
        self.max_ticks = int(scenario["runtime"]["max_ticks"])
        self.engine.begin()
        world = self.engine.world
        self.start_hp = {
            e.entity_id: float(e.state.get("hp", 0)) for e in world.entities.values()
        }
        self.possible_agents = sorted(
            e.entity_id for e in world.entities.values() if e.faction == self.side
        )
        self.agents = list(self.possible_agents)
        self.package = None
        self._totals = side_totals(
            world.snapshot()["entities"], self.side, self.objective
        )
        self._events_seen = len(world.event_memory)
        observations, infos = self._observe()
        return observations, infos

    def step(self, actions: dict[str, int]) -> tuple[dict, dict, dict, dict, dict]:
        if self.engine is None or self.package is not None:
            raise RuntimeError("reset() the training ground before stepping it")
        unknown = sorted(set(actions) - set(self.agents))
        if unknown:
            raise ValueError(f"no live agents {unknown}")
        for unit, index in actions.items():
            if not 0 <= int(index) < len(ACTIONS):
                raise ValueError(f"{unit}: action {index} is not in the table")
        self.seat.choices = {unit: int(index) for unit, index in actions.items()}
        self.seat.seen, self.seat.orders = {}, {}
        going = self.engine.step()
        world = self.engine.world
        entities = world.snapshot()["entities"]
        totals = side_totals(entities, self.side, self.objective)
        new_events = world.event_memory[self._events_seen :]
        self._events_seen = len(world.event_memory)
        rejected = sum(
            1
            for e in new_events
            if e.event_type == "ACTION_REJECTED" and e.system_id == "TRAINING_GROUND"
        )
        held = sum(
            1
            for e in entities.values()
            if e["faction"] == self.side
            and e["state"].get("status", "active") == "active"
            and self.objective
            and list(e["position"] or []) in self.objective
        )
        terms = tick_terms(self._totals, totals, held, rejected)
        self._totals = totals
        finished = not going
        if finished:
            self.package = self.engine.finish()
            achieved = mission_outcome(self.package, self.scenario)[self.side][
                "achieved"
            ]
            terms["mission_achieved"] = float(achieved)
        reward = score(terms, self.reward_spec)
        decided = dict(self.seat.seen)
        orders = dict(self.seat.orders)
        observations, infos = self._observe()
        one_side_left = totals["own_alive"] == 0 or totals["enemy_alive"] == 0
        terminations, truncations, rewards = {}, {}, {}
        for unit in self.agents:
            alive = entities[unit]["state"].get("status", "active") == "active"
            terminations[unit] = (not alive) or (finished and one_side_left)
            truncations[unit] = finished and not one_side_left and alive
            rewards[unit] = reward
            infos[unit]["decided_on"] = decided.get(unit)
            infos[unit]["order"] = orders.get(unit)
            infos[unit]["reward_terms"] = terms
        if finished:
            for unit in self.agents:
                infos[unit]["episode"] = self.episode_summary()
        self.agents = [
            u for u in self.agents if not (terminations[u] or truncations[u])
        ]
        return observations, rewards, terminations, truncations, infos

    # ── what the learner may see ────────────────────────────────────────────
    def _observe(self) -> tuple[dict[str, list[float]], dict[str, dict[str, Any]]]:
        engine = self.engine
        if engine is None:
            raise RuntimeError("reset() the training ground first")
        world = engine.world
        history = dict(engine.observed)
        history[world.tick] = world.snapshot()["entities"]
        context = context_for(self.scenario, self.side, world.resources.snapshot())
        observations, infos = {}, {}
        for unit in self.possible_agents:
            raw = observe(
                history,
                world.tick,
                self.profile,
                {"faction": self.side, "actor_id": unit},
                context,
            )
            observations[unit] = encode(
                raw,
                self.width,
                self.height,
                self.objective,
                self.max_ticks,
                self.start_hp[unit],
            )
            infos[unit] = {"observation": raw, "action_mask": mask(raw, self.objective)}
        return observations, infos

    def observation_size(self) -> int:
        return len(FEATURES)

    def action_count(self) -> int:
        return len(ACTIONS)

    def episode_summary(self) -> dict[str, Any]:
        """What the episode was and how it ended (after the last step)."""
        if self.package is None:
            raise RuntimeError("the episode has not ended")
        return {
            "draw": copy.deepcopy(self.draw),
            "faction": self.side,
            "ticks": self.package["final_world_state"]["tick"],
            "result": self.package["evaluation_result"]["winner_or_result"],
            "output_hash": self.package["reproducibility"]["output_hash"],
            "reward_spec": "{reward_id}@{version}".format(**self.reward_spec),
        }
