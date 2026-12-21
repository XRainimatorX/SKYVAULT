"""Run a criteria case on a split and judge it against its standards."""

import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from ..history import load
from ..library import OWN, find
from ..scenario_loader import load_scenario
from . import city, military
from .metrics import brier_skill, exchange_skill, median, quantile, spearman

DATA = Path(__file__).resolve().parents[3] / "data"
CRITERIA = DATA / "validation" / "criteria.json"
REPORT = DATA / "validation" / "report.json"
MILITARY_PROFILES = DATA / "domains" / "military" / "profiles.json"
CITY_CALIBRATION = DATA / "domains" / "city" / "calibration.json"


def _read(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def load_criteria(path: Path = CRITERIA) -> dict[str, Any]:
    return _read(path)


def load_report(path: Path = REPORT) -> dict[str, Any]:
    return _read(path)


def _replay(
    job: tuple[dict[str, str], dict[str, Any], dict[str, Any], list[int]],
) -> dict:
    return military.replay(*job)


def military_rows(
    case: dict[str, Any],
    split: str,
    profiles: dict[str, Any] | None = None,
    limit: int | None = None,
    workers: int = 1,
    every: int = 1,
) -> list[dict[str, Any]]:
    """
    The selected battles of the split replayed: every `every`-th by isqno,
    at most `limit` of them.
    """
    battles = [
        b
        for b in load(case["dataset"])["records"]
        if military.usable(b) and military.in_split(b, split)
    ]
    battles = battles[::every]
    battles = battles[:limit] if limit else battles
    profiles = profiles or _read(MILITARY_PROFILES)
    jobs = [(b, case["harness"], profiles, list(case["seeds"])) for b in battles]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            return list(pool.map(_replay, jobs, chunksize=4))
    return [_replay(job) for job in jobs]


def military_metrics(rows: list[dict[str, Any]], base_rate: float) -> dict[str, Any]:
    """The three military metrics of replayed battles."""
    outcomes = [r["historical_win"] for r in rows]
    ratios = [r["force_ratio"] for r in rows]
    model_trend = spearman(ratios, [r["exchange_ratio"] for r in rows])
    history_trend = spearman(ratios, [r["historical_exchange_ratio"] for r in rows])
    outcome = brier_skill([r["p_win"] for r in rows], outcomes, base_rate)
    exchange = exchange_skill(
        [r["exchange_ratio"] for r in rows],
        [r["historical_exchange_ratio"] for r in rows],
    )
    same_sign = (model_trend > 0) == (history_trend > 0)
    return {
        "battles": len(rows),
        "base_rate": round(base_rate, 6),
        "model_win_rate": round(sum(r["p_win"] for r in rows) / len(rows), 6),
        "historical_win_rate": round(sum(outcomes) / len(rows), 6),
        "metrics": {
            "outcome_skill": {
                "value": round(outcome, 6),
                "passed": outcome >= 0.0,
            },
            "exchange_skill": {
                "value": round(exchange, 6),
                "passed": exchange >= 0.0,
            },
            "exchange_trend": {
                "value": round(model_trend, 6),
                "historical": round(history_trend, 6),
                "passed": same_sign and abs(model_trend - history_trend) <= 0.3,
            },
        },
    }


def train_base_rate(case: dict[str, Any]) -> float:
    """Attacker-win rate of the training battles: the outcome baseline."""
    battles = [
        b
        for b in load(case["dataset"])["records"]
        if military.usable(b) and military.in_split(b, "train")
    ]
    return sum(b["wina"] == "1" for b in battles) / len(battles)


def city_metrics(
    case: dict[str, Any], split: str, rules_change: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The two city metrics: model dark time against the split's OE-417 events."""
    first, last = (2011, 2017) if split == "train" else (2018, 2023)
    history = city.historical_hours(load(case["dataset"])["records"], first, last)
    step_hours = float(_read(CITY_CALIBRATION)["time"]["step_hours"])
    hours: list[float] = []
    unrestored = 0
    for name in case["model"]["scenarios"]:
        path = find(OWN["scenarios"], f"{name}.json")
        if path is None:
            raise ValueError(f"no scenario {name}")
        scenario = load_scenario(path)
        if rules_change:
            repair = scenario["world_contract"]["rule_set"]["city"]["repair"]
            repair.update(rules_change)
        found = city.model_hours(scenario, list(case["model"]["seeds"]), step_hours)
        hours += found["hours"]
        unrestored += found["unrestored"]
    q25, q50, q75 = (quantile(history, q) for q in (0.25, 0.5, 0.75))
    model_median = median(hours)
    ratio = abs(math.log2(model_median / q50))
    return {
        "years": [first, last],
        "events": len(history),
        "historical_hours": {
            "q25": round(q25, 3),
            "median": round(q50, 3),
            "q75": round(q75, 3),
        },
        "model_spells": len(hours),
        "model_unrestored": unrestored,
        "model_median_hours": round(model_median, 3),
        "metrics": {
            "median_in_iqr": {
                "value": round(model_median, 3),
                "passed": q25 <= model_median <= q75,
            },
            "median_ratio": {"value": round(ratio, 6), "passed": ratio <= 1.0},
        },
    }


def run_case(
    name: str,
    split: str = "test",
    limit: int | None = None,
    workers: int = 1,
    criteria: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One case measured on one split, with every metric judged."""
    criteria = criteria or load_criteria()
    case = criteria["cases"][name]
    if name == "military_cdb90":
        rows = military_rows(case, split, limit=limit, workers=workers)
        result = military_metrics(rows, train_base_rate(case))
        result["rows"] = rows
    elif name == "city_outage_duration":
        result = city_metrics(case, split)
    else:
        raise ValueError(f"unknown case {name!r}")
    result["case"], result["split"] = name, split
    result["passed"] = all(m["passed"] for m in result["metrics"].values())
    return result


def verdicts(report: dict[str, Any]) -> dict[str, str]:
    """{case: validated | not_validated} from a report's test-split results."""
    return {
        name: "validated" if case["test"]["passed"] else "not_validated"
        for name, case in sorted(report["cases"].items())
    }
