"""District dark time in the city model against OE-417 (case city_outage_duration)."""

import copy
from typing import Any

from ..engine import SkyVaultEngine


def historical_hours(
    records: list[dict[str, str]], first_year: int, last_year: int
) -> list[float]:
    """
    Durations of the OE-417 events the criteria select in [first_year,
    last_year]: weather events, at least 50,000 customers, restoration known
    and within 60 days.
    """
    hours = []
    for row in records:
        if not first_year <= int(row["year"]) <= last_year:
            continue
        if "weather" not in row["event_type"].lower():
            continue
        if not row["customers"] or float(row["customers"]) < 50_000:
            continue
        if row["hours"] == "" or not 0 <= float(row["hours"]) <= 24 * 60:
            continue
        hours.append(float(row["hours"]))
    return hours


def hours_per_time(scenario: dict[str, Any], step_hours: float) -> float:
    """
    Hours one unit of event time stands for: a phased city counts time in
    its phase_length's unit (hours for "6_hours"), a tick-clock city counts
    step_hours a tick (calibration.json time, an assumption).
    """
    model = scenario["world_contract"]["time_model"]
    length = model.get("phase_length")
    if isinstance(length, str):
        unit = length.split("_", 1)[1]
        return {"minutes": 1 / 60, "hours": 1.0, "days": 24.0}.get(unit, step_hours)
    return step_hours


def dark_spells(package: dict[str, Any]) -> list[tuple[str, int, int | None]]:
    """(district, time power was lost, time it came back or None) from the events."""
    lost: dict[str, int] = {}
    spells: list[tuple[str, int, int | None]] = []
    for event in package["event_memory"]:
        data = event.get("data", {})
        if "powered" not in data or event.get("target_entity_id") is None:
            continue
        district, time = event["target_entity_id"], int(event["time"])
        if not data["powered"]:
            lost.setdefault(district, time)
        elif district in lost:
            spells.append((district, lost.pop(district), time))
    spells += [(d, t, None) for d, t in sorted(lost.items())]
    return spells


def model_hours(
    scenario: dict[str, Any], seeds: list[int], step_hours: float
) -> dict[str, Any]:
    """{hours, unrestored}: every restored dark spell over the seeds, in hours."""
    scale = hours_per_time(scenario, step_hours)
    hours: list[float] = []
    unrestored = 0
    for seed in seeds:
        variant = copy.deepcopy(scenario)
        variant["runtime"]["random_seed"] = seed
        package = SkyVaultEngine(variant).run()
        for _, start, end in dark_spells(package):
            if end is None:
                unrestored += 1
            else:
                hours.append((end - start) * scale)
    return {"hours": sorted(hours), "unrestored": unrestored}
