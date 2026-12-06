"""What a calibration may change, applied: criteria.json's allowed parameters only.

Important:
data/validation/calibration.json records, per case, the candidate the
training-split search chose (scripts/dev/calibrate_military.py for the
military case; the city's single parameter is swept by hand) and the search
it came from. Choosing is not adopting: run_validation adopts a choice only
when every test standard passes with it.
"""

import copy
import fnmatch
import json
from pathlib import Path
from typing import Any

from ..domains.military.profiles import load_profiles

CALIBRATION = (
    Path(__file__).resolve().parents[3] / "data" / "validation" / "calibration.json"
)


def allowed(parameter: str, patterns: list[str]) -> bool:
    """Whether a dotted parameter name matches one of the criteria's patterns."""
    return any(fnmatch.fnmatchcase(parameter, pattern) for pattern in patterns)


def calibrated_profiles(
    choice: dict[str, float], profiles: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    The military profiles with a choice applied: a plain dotted name sets the
    value; a name with '*' multiplies every match (units.*.ammo: 2.0 doubles
    every unit's ammunition, rounded to whole rounds).
    """
    changed = copy.deepcopy(profiles or load_profiles())
    for name, value in sorted(choice.items()):
        group, *rest = name.split(".")
        if rest[0] == "*":
            for entry in changed[group].values():
                old = entry[rest[1]]
                new = old * value
                entry[rest[1]] = (
                    int(round(new)) if isinstance(old, int) else round(new, 4)
                )
        else:
            changed[group][rest[0]] = value
    return changed


def load_calibration(path: Path = CALIBRATION) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data
