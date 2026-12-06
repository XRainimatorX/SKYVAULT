"""Cities on real maps (Phase 24): the specs in data/domains/city/geo/, built.

Important:
They are kept apart from the reference cities (data/domains/city/scenarios/)
so the reference cities' calibration and sensitivity analysis do not change
when a real city is added. scripts/data/build_geo.py writes the spec from
data/geo/<site>/ and the files from the spec; a test checks both are current.
"""

import json
from pathlib import Path
from typing import Any

from ...compiler import publish
from .calibration import load_calibration
from .reference import load_rules
from .scenario import build_city_scenario

GEO_SPECS = Path(__file__).resolve().parents[4] / "data" / "domains" / "city" / "geo"


def geo_city_scenarios() -> dict[str, dict[str, Any]]:
    """Every real-map city spec, built: {scenario_id: scenario}."""
    rules, calibration = load_rules(), load_calibration()
    built = {}
    for path in sorted(GEO_SPECS.glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        built[spec["scenario_id"]] = build_city_scenario(spec, rules, calibration)
    return built


def city_files() -> dict[str, Any]:
    """The real cities as data/ keeps them (worlds/ and scenarios/ documents)."""
    return publish(
        {
            f"{s['scenario_id']}/{s['scenario_version']}.json": s
            for s in geo_city_scenarios().values()
        }
    )
