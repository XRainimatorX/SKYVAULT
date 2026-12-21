"""The world draft: the few values a request decides (Phase 26, step AH).

Important:
A generated world is a committed site template with a handful of values
changed. Those values are the draft. Each is kept with where it came from:

    value         what the world will use
    quote         the words in the source that say it (extracted values)
    source_id     the input it came from: a NEXUS task, an EIDEN-01 document,
                  a real-data record, a STARTX assumption, or the template
    origin        extracted | real_data | startx | template
    alternatives  the other values the source leaves open (a range, two
                  extractors that disagree); each becomes a branch
    extractor     who read it (rule, or a model id)
    confidence    set by worldgen.confidence, never by a model

coerce checks a value against its field (type, range, enum, the site's
places) and returns None for one that does not fit, so a model's mistake
leaves the template value in place instead of breaking the world.
"""

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parents[3] / "data" / "worldgen"
ROOT = Path(__file__).resolve().parents[3]

DOMAINS = ("military", "city", "airspace")
DOCTRINES = ("aggressive", "overwatch", "defensive")
HAZARDS = ("flood", "fire", "substation_failure")

# field -> (domain or "common", kind, bounds or choices)
FIELDS: dict[str, tuple[str, str, Any]] = {
    "domain": ("common", "enum", DOMAINS),
    "site": ("common", "site", None),
    "duration_ticks": ("common", "int", (5, 80)),
    "attacker_units": ("military", "int", (1, 16)),
    "defender_units": ("military", "int", (1, 16)),
    "defender_mission": ("military", "enum", ("hold", "delay")),
    "attacker_doctrine": ("military", "enum", DOCTRINES),
    "defender_doctrine": ("military", "enum", DOCTRINES),
    "hazard": ("city", "enum", HAZARDS),
    "hazard_target": ("city", "place", None),
    "hazard_onset_tick": ("city", "int", (0, 79)),
    "hazard_duration_ticks": ("city", "int", (1, 80)),
    "hazard_severity": ("city", "float", (0.0, 1.0)),
    "repair_crews": ("city", "int", (0, 6)),
    "waves": ("airspace", "int", (1, 4)),
    "drones_per_wave": ("airspace", "int", (1, 8)),
    "altitude": ("airspace", "enum", ("low", "medium")),
    "first_wave_tick": ("airspace", "int", (1, 40)),
    "target": ("airspace", "place", None),
}
DESCRIPTIONS = {
    "domain": "military, city or airspace",
    "site": "the site id the place is",
    "duration_ticks": "how many turns, ticks or phases the run lasts",
    "attacker_units": "how many soldiers or units the attacking side has",
    "defender_units": "how many soldiers or units the defending side has",
    "defender_mission": "hold (keep the position) or delay (a delaying action)",
    "attacker_doctrine": "the attacker's doctrine: aggressive, overwatch or defensive",
    "defender_doctrine": "the defender's doctrine: aggressive, overwatch or defensive",
    "hazard": "flood, fire, or substation_failure (an attack or sabotage on a "
    "substation)",
    "hazard_target": "the place id the hazard strikes",
    "hazard_onset_tick": "the tick or phase the hazard starts",
    "hazard_duration_ticks": "how many ticks or phases the hazard lasts",
    "hazard_severity": "the hazard's severity between 0 and 1",
    "repair_crews": "how many repair crews the city has",
    "waves": "how many waves of drones attack",
    "drones_per_wave": "how many drones each wave has",
    "altitude": "low or medium altitude",
    "first_wave_tick": "the tick the first wave arrives",
    "target": "the place id the drones attack",
}


def sites(path: Path = DATA / "sites.json") -> dict[str, dict[str, Any]]:
    """The site catalogue by id."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {site["site_id"]: site for site in data["sites"]}


def template(site: dict[str, Any]) -> dict[str, Any]:
    """The committed domain spec a site stands on."""
    return json.loads((ROOT / site["template"]).read_text(encoding="utf-8"))


def fields_for(domain: str) -> list[str]:
    """The draft fields a world of this domain has, common ones first."""
    return [
        name for name, (owner, _, _) in FIELDS.items() if owner in ("common", domain)
    ]


def coerce(
    name: str,
    value: Any,
    site: dict[str, Any] | None = None,
    catalogue: dict[str, dict[str, Any]] | None = None,
) -> Any:
    """value as field name takes it, or None when it does not fit."""
    if value is None or name not in FIELDS:
        return None
    _, kind, rule = FIELDS[name]
    if kind == "enum":
        text = str(value).strip().lower()
        return text if text in rule else None
    if kind == "site":
        text = str(value).strip().lower()
        known = catalogue if catalogue is not None else sites()
        return text if text in known else None
    if kind == "place":
        text = str(value).strip().lower()
        places = (site or {}).get("places", {})
        return text if text in places else None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    low, high = rule
    if kind == "int":
        if number != int(number):
            return None
        number = int(number)
    if not low <= number <= high:
        return None
    return number


def entry(
    value: Any,
    origin: str,
    source_id: str,
    quote: str = "",
    extractor: str = "",
    alternatives: list[Any] | None = None,
) -> dict[str, Any]:
    """One draft value with where it came from (confidence set later)."""
    return {
        "value": value,
        "quote": quote,
        "source_id": source_id,
        "origin": origin,
        "extractor": extractor,
        "alternatives": list(alternatives or []),
        "confidence": None,
    }
