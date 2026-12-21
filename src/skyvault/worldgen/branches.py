"""Where the sources leave a value open, run every version (Phase 26, step AJ).

Important:
The user's answer for low confidence: make several branches, one per
uncertain part, run them together, and compare how far the results differ.

A draft value is uncertain when its source leaves several values open
(alternatives: a range, two extractors that disagree), when its confidence
is below the registered threshold (the other version is the template's), or
when a STARTX assumption sets it. The base branch takes every value as the
draft holds it; each other branch changes exactly one uncertain value, so a
difference in results points at one cause. At most max_branches run; the
rest are listed as not run, never dropped silently, and so is a branch whose
one change makes a world the builder refuses (generate keeps the reason).

Each branch runs seeds_per_branch seeds; divergence is the spread of the
pass rate (evaluation_result.overall_judgement.status), as registered.
"""

import copy
import statistics
from typing import Any

from ..engine import SkyVaultEngine


def uncertain(
    draft: dict[str, dict[str, Any]],
    template: dict[str, Any],
    threshold: float,
) -> list[tuple[str, Any, str, str]]:
    """(field, other value, why, source id) for every version worth running."""
    found: list[tuple[str, Any, str, str]] = []
    for name, item in draft.items():
        if name in ("domain", "site"):
            continue
        seen = {repr(item["value"])}
        for value in item["alternatives"]:
            if repr(value) not in seen:
                seen.add(repr(value))
                found.append((name, value, "alternative", item["source_id"]))
        confidence = item["confidence"]
        if (
            item["origin"] != "template"
            and confidence is not None
            and confidence < threshold
            and repr(template.get(name)) not in seen
            and template.get(name) is not None
        ):
            seen.add(repr(template[name]))
            found.append((name, template[name], "low_confidence", "template"))
        for assumption in item.get("startx", []):
            if repr(assumption["value"]) not in seen:
                seen.add(repr(assumption["value"]))
                found.append(
                    (name, assumption["value"], "startx", assumption["source_id"])
                )
    return found


def plan(
    draft: dict[str, dict[str, Any]],
    template: dict[str, Any],
    threshold: float,
    max_branches: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(branches to run, branches not run): the base first, one change each."""
    base = {name: item["value"] for name, item in draft.items()}
    branches = [{"branch_id": "b0", "changes": {}, "why": "base", "values": base}]
    skipped: list[dict[str, Any]] = []
    for n, (name, value, why, source) in enumerate(
        uncertain(draft, template, threshold)
    ):
        branch = {
            "branch_id": f"b{n + 1}",
            "changes": {name: value},
            "why": why,
            "source_id": source,
            "values": {**base, name: value},
        }
        (branches if len(branches) < max_branches else skipped).append(branch)
    return branches, skipped


def run(compiled: dict[str, Any], seeds: int) -> dict[str, Any]:
    """The branch run seeds times: pass rate, mean score, every outcome."""
    outcomes = []
    for seed in range(1, seeds + 1):
        scenario = copy.deepcopy(compiled)
        scenario["runtime"]["random_seed"] = seed
        scenario["runtime"]["random_seed_policy"] = "fixed"
        result = SkyVaultEngine(scenario).run()
        evaluation = result["evaluation_result"]
        outcomes.append(
            {
                "seed": seed,
                "status": evaluation["overall_judgement"]["status"],
                "result": evaluation["winner_or_result"],
                "overall_score": round(float(evaluation["overall_score"]), 4),
                "output_hash": result["reproducibility"].get("output_hash"),
            }
        )
    passed = sum(1 for o in outcomes if o["status"] == "pass")
    return {
        "pass_rate": round(passed / len(outcomes), 4),
        "mean_score": round(statistics.fmean(o["overall_score"] for o in outcomes), 4),
        "outcomes": outcomes,
    }


def compare(runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """How far the branches' results differ; names no branch to take."""
    rates = [r["pass_rate"] for r in runs.values()]
    scores = [r["mean_score"] for r in runs.values()]
    return {
        "branches": len(runs),
        "pass_rate": {b: r["pass_rate"] for b, r in runs.items()},
        "mean_score": {b: r["mean_score"] for b, r in runs.items()},
        "divergence": round(max(rates) - min(rates), 4) if rates else 0.0,
        "score_spread": round(max(scores) - min(scores), 4) if scores else 0.0,
    }
