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
    REPORT.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(data["swap"]), data["qualified"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
