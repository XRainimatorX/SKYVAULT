"""Phase 26 acceptance: world generation (Definition, Formal Spec 20 E / 19).

Important:
The Definition calls SKYVAULT an AI-operated world engine; section 20 E
asks for an LLM-assisted scenario builder with RAG, entity extraction and
confidence scoring, section 19 for intelligence turned into scenarios. The
imperial AI source rules (docs/plan/imperial_ai_rules.md) decide which
models may do it.

sovereign_models: no closed model API under the core; every registered
model passes the iron law; at least two families from different
organisations and countries ran the whole benchmark validly; replaying
the committed recordings reproduces every model's committed result.

generated_worlds: real requests with all four inputs become worlds that
are labelled generated, carry each input as its section 11.3 source type,
branch where the sources leave values open, and go to review with a
package that chooses nothing; the commercial edition refuses intelligence.
"""

import json
from pathlib import Path
from typing import Any

from ..worldgen.benchmark import REPORT, benchmark, evaluate
from ..worldgen.guard import closed_api_dependencies, closed_api_uses
from ..worldgen.models import registry
from ..worldgen.pipeline import generate
from ..worldgen.request import RequestRefused
from .service import Service

ROOT = Path(__file__).resolve().parents[3]
COMPARED = (
    "field_accuracy",
    "citation_precision",
    "quote_says_rate",
    "validity",
    "qualified",
    "fields_correct",
    "quotes",
)


def sovereign_models(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    closed = closed_api_uses(ROOT / "src") + closed_api_dependencies(
        ROOT / "pyproject.toml"
    )
    models = registry()
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    replayed: dict[str, bool | str] = {}
    for model_id in models:
        committed = report["backends"].get(model_id)
        if committed is None:
            replayed[model_id] = "not in the report"
            continue
        again = evaluate(model_id, replay=True, seeds=1)
        replayed[model_id] = all(again[k] == committed[k] for k in COMPARED)
    return {
        "passed": not closed
        and len({m["organisation"] for m in models.values()}) >= 2
        and report["swap"]["passed"]
        and all(v is True for v in replayed.values()),
        "evidence": {
            "closed_api_uses": closed or "none",
            "families": sorted(
                {
                    f"{m['family']} ({m['organisation']}, {m['country']})"
                    for m in models.values()
                }
            ),
            "swap": report["swap"],
            "criteria_version": report["criteria_version"],
            "results": {
                b: {
                    k: r[k]
                    for k in (
                        "field_accuracy",
                        "citation_precision",
                        "validity",
                        "qualified",
                    )
                }
                for b, r in report["backends"].items()
            },
            "replay_reproduces_report": replayed,
        },
    }


def generated_worlds(s: Service, shared: dict[str, Any]) -> dict[str, Any]:
    requests = {r["request_id"]: r for r in benchmark()[0]}
    sensitive = generate(requests["bm_mil_04"], seeds=2)
    real = generate(requests["bm_mil_03"], seeds=2)
    types: dict[str, str] = {}
    for package in (sensitive, real):
        provenance = package["worlds"]["b0"]["scenario"]["data_provenance"]
        types.update(
            {src["source_type"]: src["source_id"] for src in provenance["sources"]}
        )
    review = sensitive["review"] or {}
    try:
        generate(requests["bm_city_03"], edition_id="commercial", seeds=1)
        commercial = "accepted intelligence"
    except RequestRefused as refused:
        commercial = f"refused: {refused}"
    labelled = all(
        p["generated"]
        and p["worlds"]["b0"]["world"]["data_provenance"]["source_type"] == "generated"
        and p["worlds"]["b0"]["scenario"]["identity"]["scenario_id"].startswith("gen_")
        for p in (sensitive, real)
    )
    return {
        "passed": labelled
        and {"manual_input", "EIDEN_01", "STARTX", "external_data", "historical_record"}
        <= set(types)
        and len(sensitive["branches"]) > 1
        and sensitive["verdict"] == "review"
        and review.get("may_execute_final_decision") is False
        and real["verdict"] == "auto"
        and commercial.startswith("refused")
        and bool(sensitive["record"]["draft"]),
        "evidence": {
            "source_types": types,
            "generated_label": labelled,
            "branches": {
                b["branch_id"]: (b["why"], b["changes"], b["run"]["pass_rate"])
                for b in sensitive["branches"]
            },
            "divergence": sensitive["comparison"]["divergence"],
            "review_triggers": review.get("triggers"),
            "real_data_verdict": real["verdict"],
            "commercial_edition": commercial,
        },
    }


WORLDGEN_CHECKS = {
    "sovereign_models": sovereign_models,
    "generated_worlds": generated_worlds,
}
