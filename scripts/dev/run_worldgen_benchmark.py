"""Run the pre-registered world generation benchmark (Phase 26).

    python scripts/dev/run_worldgen_benchmark.py [backend ...]

With no backend: the rule extractor and every registered model. A model runs
on its local weights (scripts/data/fetch_models.py) and every completion is
recorded under data/worldgen/recordings/<model_id>/, so the report can be
reproduced with no weights (--replay). Writes data/worldgen/report.json.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from skyvault.worldgen.benchmark import REPORT, evaluate, report  # noqa: E402
from skyvault.worldgen.models import registry  # noqa: E402


# what happened on the way to the committed report, kept with it
NOTES = [
    "2026-12-06: the first live run of mistral-7b-instruct-v0.3-q4km gave "
    "validity 0.75: bm_city_01, bm_city_02 and bm_city_04 failed because a "
    "branch changing only the hazard to substation_failure aimed it at a "
    "district, the city builder refused it, and generate let that one branch "
    "fail the whole generation. That was a pipeline bug, not the model's: a "
    "refused branch is now reported in branches_not_run and the base world "
    "must still build. The report was then produced again from the same "
    "recordings (no model ran again, no prompt changed); extraction metrics "
    "are unchanged.",
    "The rule extractor was written after the benchmark's text: its 82/82 "
    "shows the pipeline works, not a fair baseline for the models.",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("backends", nargs="*")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    models = registry()
    backends = args.backends or ["rule", *models]
    results = []
    for backend in backends:
        result = evaluate(backend, replay=args.replay, record=not args.replay)
        results.append(result)
        print(
            f"{backend}: accuracy {result['field_accuracy']} "
            f"({result['fields_correct']}/{result['fields_total']}), citation "
            f"{result['citation_precision']}, says {result['quote_says_rate']}, "
            f"validity {result['validity']}, qualified {result['qualified']}, "
            f"model {result['model_seconds']} s",
            flush=True,
        )
    data = report(results, models)
    data["notes"] = NOTES
    REPORT.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(data["swap"]), data["qualified"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
