"""Search the military pack's allowed parameters on the CDB90 training battles.

    python3 scripts/dev/calibrate_military.py [--workers 4]

Phase 24 (criteria.json, military_cdb90.calibration): only parameters the
criteria allow are changed, only training battles are run (every third by
isqno is held out for the test), one seed per battle on every third training
battle. Each candidate is scored by the sum of the three training metrics
(the trend as minus its distance from the historical correlation); the
best is printed for a full three-seed training run and, if adopted, one
judgement on the test battles (scripts/dev/run_validation.py).
"""

import argparse
import copy
import itertools
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault.domains.military.profiles import load_profiles  # noqa: E402
from skyvault.validation.run import (  # noqa: E402
    load_criteria,
    military_metrics,
    military_rows,
    train_base_rate,
)
from skyvault.validation.tuning import calibrated_profiles  # noqa: E402

GRID = {
    "morale.retreat_threshold": [25, 45, 65],
    "morale.morale_loss_when_hit": [10, 20],
    "units.*.ammo": [1.0, 2.0],
    "weapons.*.accuracy": [1.0, 0.6],
}


def score(metrics: dict) -> float:
    m = metrics["metrics"]
    trend = -abs(m["exchange_trend"]["value"] - m["exchange_trend"]["historical"])
    return m["outcome_skill"]["value"] + m["exchange_skill"]["value"] + trend


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    criteria = load_criteria()
    case = copy.deepcopy(criteria["cases"]["military_cdb90"])
    case["seeds"] = case["seeds"][:1]
    base_rate = train_base_rate(case)
    profiles = load_profiles()
    results = []
    names = sorted(GRID)
    for values in itertools.product(*(GRID[n] for n in names)):
        choice = dict(zip(names, values, strict=True))
        rows = military_rows(
            case,
            "train",
            calibrated_profiles(choice, profiles),
            workers=args.workers,
            every=3,
        )
        found = military_metrics(rows, base_rate)
        results.append({"choice": choice, "score": round(score(found), 6), **found})
        values = {k: v["value"] for k, v in found["metrics"].items()}
        print(json.dumps({"choice": choice, "score": results[-1]["score"], **values}))
    results.sort(key=lambda r: -r["score"])
    print("best:", json.dumps(results[0]["choice"]))
    if args.output:
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
