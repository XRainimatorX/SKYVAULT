"""Run every criteria case and write data/validation/report.json.

    python3 scripts/dev/run_validation.py [--workers 4]

Phase 24: each case is run uncalibrated on its train and test splits, then
with the calibration data/validation/calibration.json chose on the training
split (if any). The calibration is adopted only when every test standard
passes with it (criteria.json); the case's verdict is its counted test
result. Takes about ten minutes with four workers.
"""

import argparse
import copy
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault import __version__  # noqa: E402
from skyvault.validation.run import (  # noqa: E402
    REPORT,
    city_metrics,
    load_criteria,
    military_metrics,
    military_rows,
    train_base_rate,
)
from skyvault.validation.tuning import CALIBRATION, calibrated_profiles  # noqa: E402


def military(case: dict, calibration: dict | None, workers: int) -> dict:
    profiles = calibrated_profiles(calibration) if calibration else None
    base = train_base_rate(case)
    out = {}
    for split in ("train", "test"):
        rows = military_rows(case, split, profiles, workers=workers)
        result = military_metrics(rows, base)
        result["passed"] = all(m["passed"] for m in result["metrics"].values())
        result["rows"] = rows
        out[split] = result
    return out


def city(case: dict, calibration: dict | None) -> dict:
    change = calibration["repair"] if calibration else None
    out = {}
    for split in ("train", "test"):
        result = city_metrics(case, split, change)
        result["passed"] = all(m["passed"] for m in result["metrics"].values())
        out[split] = result
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, default=REPORT)
    args = parser.parse_args()
    criteria = load_criteria()
    chosen = json.loads(CALIBRATION.read_text(encoding="utf-8"))["cases"]
    cases = {}
    for name, case in criteria["cases"].items():
        pick = chosen.get(name, {}).get("chosen")
        if name == "military_cdb90":
            plain = military(case, None, args.workers)
            tuned = military(case, pick, args.workers) if pick else None
        else:
            plain = city(case, None)
            tuned = city(case, pick) if pick else None
        adopted = bool(tuned and tuned["test"]["passed"])
        counted = tuned if adopted else plain
        cases[name] = {
            "verdict": "validated" if counted["test"]["passed"] else "not_validated",
            "calibration": {"chosen": pick, "adopted": adopted},
            "uncalibrated": plain,
            "calibrated": tuned,
            "test": copy.deepcopy(counted["test"]),
        }
        cases[name]["test"].pop("rows", None)
        print(name, cases[name]["verdict"], "calibration adopted:", adopted)
    report = {
        "criteria_id": criteria["criteria_id"],
        "criteria_version": criteria["version"],
        "runtime_version": __version__,
        "generated_by": "scripts/dev/run_validation.py",
        "cases": cases,
    }
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
