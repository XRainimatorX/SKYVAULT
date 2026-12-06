"""The pre-registered world generation benchmark (Phase 26, step AK).

Important:
data/worldgen/criteria.json was committed before any model ran on
data/worldgen/benchmark/. evaluate scores one backend:

    field_accuracy      the extractor's own draft (before the cross-check)
                        against the gold values
    citation_precision  its quotes that are in the source they name
    quote_says_rate     its quotes that also say the value (reported, no
                        standard: criteria 1.1)
    validity            requests whose full generation (every branch built,
                        published, compiled and run) succeeds

A model runs once per prompt: evaluate(record=True) keeps every completion
as a recording, and the generation that follows replays them. With
replay=True nothing runs but the recordings, which is how tests and
acceptance reproduce the committed report with no weights.
"""

import json
import time
from pathlib import Path
from typing import Any

from .compose import GenerationError
from .confidence import criteria, quote_says, quote_verified
from .draft import DATA, sites
from .extract import LLMExtractor, RuleExtractor
from .models import RECORDINGS, RecordingModel, ReplayModel, TextModel, load_model
from .pipeline import generate
from .request import sources, validate_request
from .retrieval import retrieve

BENCHMARK = DATA / "benchmark"
REPORT = DATA / "report.json"


def benchmark() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    requests = json.loads((BENCHMARK / "requests.json").read_text(encoding="utf-8"))
    gold = json.loads((BENCHMARK / "gold.json").read_text(encoding="utf-8"))
    return requests["requests"], gold["gold"]


def correct(value: Any, wanted: Any) -> bool:
    if isinstance(wanted, list):
        return value in wanted
    return bool(value == wanted)


def _aliases(name: str, value: Any, draft: dict[str, Any]) -> tuple[str, ...]:
    catalogue = sites()
    if name == "site":
        return tuple(catalogue.get(str(value), {}).get("aliases", ()))
    site = catalogue.get(str((draft.get("site") or {}).get("value")), {})
    if name in ("hazard_target", "target"):
        return tuple(site.get("places", {}).get(str(value), ()))
    return ()


def score_draft(
    draft: dict[str, Any], gold: dict[str, Any], known: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """One request: which gold values the draft got, and how its quotes hold."""
    fields = {
        name: {
            "gold": wanted,
            "got": (draft.get(name) or {}).get("value"),
            "correct": correct((draft.get(name) or {}).get("value"), wanted),
        }
        for name, wanted in gold.items()
    }
    quotes = in_source = says = 0
    for name, item in draft.items():
        if not item.get("quote"):
            continue
        quotes += 1
        source = known.get(item["source_id"])
        present = source is not None and quote_verified(item["quote"], source["text"])
        in_source += present
        says += present and quote_says(
            item["value"], item["quote"], _aliases(name, item["value"], draft)
        )
    return {"fields": fields, "quotes": quotes, "in_source": in_source, "says": says}


def evaluate(
    backend: str,
    replay: bool = False,
    record: bool = False,
    recordings: Path = RECORDINGS,
    seeds: int | None = None,
) -> dict[str, Any]:
    """
    The backend ('rule' or a registered model id) on the whole benchmark.

    seeds: per branch (None: the registered number). The scored metrics and
    validity do not depend on it; verdicts and divergence do, so the
    committed report uses the registered number and acceptance, which
    compares only the metrics, replays with one.
    """
    requests, gold = benchmark()
    rules = criteria()
    model: TextModel | None = None
    replayer: TextModel | None = None
    if backend != "rule":
        if replay:
            model = ReplayModel(backend, recordings)
        else:
            inner = load_model(backend, replay=False)
            model = RecordingModel(inner, recordings) if record else inner
        replayer = ReplayModel(backend, recordings) if (replay or record) else model
    per_request: dict[str, Any] = {}
    right = total = quotes = in_source = says = valid = 0
    seconds = 0.0
    for data in requests:
        request = validate_request(data)
        known = sources(request)
        retrieved = retrieve(request)
        started = time.perf_counter()
        if model is None:
            draft, completions = RuleExtractor().extract(request, retrieved)
        else:
            draft, completions = LLMExtractor(model).extract(request, retrieved)
        seconds += sum(c.seconds for c in completions)
        scored = score_draft(draft, gold[request["request_id"]], known)
        try:
            package = generate(
                data, model=replayer, qualified_models=set(), seeds=seeds
            )
            outcome = {
                "valid": True,
                "verdict": package["verdict"],
                "triggers": (package["review"] or {}).get("triggers", []),
                "branches": len(package["branches"]),
                "divergence": package["comparison"]["divergence"],
            }
        except (GenerationError, ValueError, KeyError) as error:
            outcome = {"valid": False, "error": f"{type(error).__name__}: {error}"}
        scored["generation"] = outcome
        scored["extract_seconds"] = round(sum(c.seconds for c in completions), 3)
        scored["wall_seconds"] = round(time.perf_counter() - started, 3)
        per_request[request["request_id"]] = scored
        right += sum(f["correct"] for f in scored["fields"].values())
        total += len(scored["fields"])
        quotes += scored["quotes"]
        in_source += scored["in_source"]
        says += scored["says"]
        valid += outcome["valid"]
    metrics = rules["metrics"]
    accuracy = round(right / total, 4) if total else 0.0
    precision = round(in_source / quotes, 4) if quotes else 0.0
    validity = round(valid / len(requests), 4)
    result = {
        "backend": backend,
        "field_accuracy": accuracy,
        "fields_correct": right,
        "fields_total": total,
        "citation_precision": precision,
        "quotes": quotes,
        "quote_says_rate": round(says / quotes, 4) if quotes else 0.0,
        "validity": validity,
        "model_seconds": round(seconds, 1),
        "per_request": per_request,
    }
    if backend == "rule":
        result["qualified"] = None
    else:
        result["qualified"] = bool(
            accuracy >= metrics["field_accuracy"]["standard"]
            and precision >= metrics["citation_precision"]["standard"]
        )
    return result


def report(results: list[dict[str, Any]], registry: dict[str, Any]) -> dict[str, Any]:
    """The benchmark report over every backend, judged against the criteria."""
    rules = criteria()
    families = {}
    for result in results:
        entry = registry.get(result["backend"])
        if entry is not None and result["validity"] == 1.0:
            families[entry["family"]] = (entry["organisation"], entry["country"])
    organisations = {o for o, _ in families.values()}
    countries = {c for _, c in families.values()}
    return {
        "report_id": "worldgen_benchmark_report",
        "criteria_version": rules["version"],
        "backends": {r["backend"]: r for r in results},
        "swap": {
            "families_valid": sorted(families),
            "organisations": sorted(organisations),
            "countries": sorted(countries),
            "passed": len(families) >= 2
            and len(organisations) >= 2
            and len(countries) >= 2,
        },
        "qualified": sorted(r["backend"] for r in results if r.get("qualified")),
    }
