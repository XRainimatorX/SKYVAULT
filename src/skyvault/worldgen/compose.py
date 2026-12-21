"""From a draft to a world the engine accepts (Phase 26, step AI).

Important:
The model never writes a world. compose lays the draft's values over the
committed domain spec of the chosen site (the standard format each domain's
builder reads), and build hands that spec to the same builder the committed
scenarios go through, then writes the result as a section 2 world contract
and a section 3.3 scenario (compiler.publish) and compiles that document
back (compile_scenario). A world that fails any of these is not generated.

template_values reads, from the template, the value each draft field
already has, so a draft that leaves a field out keeps the template, and a
side or a raid that the draft does not change is left exactly as written.
"""

import copy
from typing import Any

from ..compiler import compile_scenario, publish
from ..domains.airspace.reference import load_rules as airspace_rules
from ..domains.airspace.scenario import build_airspace_scenario
from ..domains.city.calibration import load_calibration
from ..domains.city.reference import load_rules as city_rules
from ..domains.city.scenario import build_city_scenario
from ..domains.military.profiles import load_profiles
from ..domains.military.scenario import build_scenario
from .draft import fields_for, template


class GenerationError(ValueError):
    """A draft the site's builder or the contracts do not accept."""


def _units(faction: dict[str, Any]) -> int:
    return sum(len(group["units"]) for group in faction["groups"])


def template_values(site: dict[str, Any]) -> dict[str, Any]:
    """What every draft field of this site is in its committed template."""
    spec = template(site)
    values: dict[str, Any] = {
        "domain": site["domain"],
        "site": site["site_id"],
        "duration_ticks": spec["max_ticks"],
    }
    if site["domain"] == "military":
        attacker = spec["factions"][site["attacker"]]
        defender = spec["factions"][site["defender"]]
        values.update(
            attacker_units=_units(attacker),
            defender_units=_units(defender),
            attacker_doctrine=attacker["doctrine"],
            defender_doctrine=defender["doctrine"],
            defender_mission=defender["mission"]["type"],
        )
    elif site["domain"] == "city":
        crews = spec["forces"].get("repair_crews", [])
        values["repair_crews"] = len(crews)
        disasters = spec.get("disasters") or []
        incidents = spec.get("incidents") or []
        if disasters:
            first = disasters[0]
            values.update(
                hazard=first["type"],
                hazard_target=first.get("district"),
                hazard_onset_tick=first["tick"],
                hazard_duration_ticks=first.get("duration"),
                hazard_severity=first.get("severity"),
            )
        elif incidents:
            first = incidents[0]
            values.update(
                hazard=first["type"],
                hazard_target=first["target"],
                hazard_onset_tick=first["tick"],
            )
    else:
        threats = spec["threats"]
        values.update(
            waves=len(threats),
            drones_per_wave=len(threats[0]["from"]),
            altitude=threats[0]["altitude"],
            first_wave_tick=threats[0]["tick"],
            target=threats[0]["target"],
        )
    return {k: v for k, v in values.items() if k in fields_for(site["domain"])}


def composition(count: int) -> list[str]:
    """A side of count soldiers: a leader, a machine gun in every four."""
    if count == 1:
        return ["rifleman"]
    return ["squad_leader"] + [
        "machine_gunner" if i % 4 == 2 else "rifleman" for i in range(count - 1)
    ]


def _military(spec: dict[str, Any], site: dict[str, Any], v: dict[str, Any]) -> None:
    terrain = load_profiles()["terrain"]
    passable = {t["symbol"] for t in terrain.values() if t["move_cost"] is not None}
    rows = spec["map"]
    cells = [
        (x, y)
        for y, row in enumerate(rows)
        for x, symbol in enumerate(row)
        if symbol in passable
    ]
    ticks = int(v["duration_ticks"])
    spec["max_ticks"] = ticks
    factions = spec["factions"]
    attacker, defender = site["attacker"], site["defender"]
    objective = factions[attacker]["mission"].get("objective") or factions[defender][
        "mission"
    ].get("objective")
    taken: set[tuple[int, int]] = set()
    for side, key in ((defender, "defender"), (attacker, "attacker")):
        faction = factions[side]
        faction["doctrine"] = v[f"{key}_doctrine"]
        count = int(v[f"{key}_units"])
        if count != _units(faction):
            anchors = [tuple(g["anchor"]) for g in faction["groups"]]
            spots = sorted(
                (c for c in cells if c not in taken),
                key=lambda c: (
                    min(max(abs(c[0] - a[0]), abs(c[1] - a[1])) for a in anchors),
                    c[1],
                    c[0],
                ),
            )[:count]
            if len(spots) < count:
                raise GenerationError(f"{site['site_id']}: no room for {count} units")
            taken.update(spots)
            faction["groups"] = [
                {
                    "name": f"{key.title()} {i + 1}",
                    "formation": "line",
                    "anchor": list(spot),
                    "units": [kind],
                }
                for i, (spot, kind) in enumerate(
                    zip(spots, composition(count), strict=True)
                )
            ]
        mission = faction["mission"]
        if "deadline" in mission:
            mission["deadline"] = ticks
    chosen = v["defender_mission"]
    mission = factions[defender]["mission"]
    if chosen != mission["type"]:
        if chosen == "hold" and not objective:
            raise GenerationError(f"{site['site_id']}: nothing to hold")
        factions[defender]["mission"] = (
            {"type": "hold", "objective": copy.deepcopy(objective), "deadline": ticks}
            if chosen == "hold"
            else {"type": "delay", "deadline": ticks}
        )


def _city(spec: dict[str, Any], v: dict[str, Any], base: dict[str, Any]) -> None:
    spec["max_ticks"] = int(v["duration_ticks"])
    districts = [d["id"] for d in spec["districts"]]
    substations = [s["id"] for s in spec["power"]["substations"]]
    keys = (
        "hazard",
        "hazard_target",
        "hazard_onset_tick",
        "hazard_duration_ticks",
        "hazard_severity",
    )
    if v.get("hazard") and any(v.get(k) != base.get(k) for k in keys):
        hazard = v["hazard"]
        target = v.get("hazard_target")
        onset = int(v.get("hazard_onset_tick") or 1)
        if hazard == "substation_failure":
            if target not in substations:
                raise GenerationError(
                    f"no substation {target!r} in {spec['scenario_id']}"
                )
            spec["incidents"] = [
                {"tick": onset, "type": "substation_failure", "target": target}
            ]
            spec["disasters"] = []
        else:
            if target not in districts:
                raise GenerationError(
                    f"no district {target!r} in {spec['scenario_id']}"
                )
            spec["disasters"] = [
                {
                    "type": hazard,
                    "tick": onset,
                    "district": target,
                    "severity": float(v.get("hazard_severity") or 0.5),
                    "duration": int(v.get("hazard_duration_ticks") or 8),
                }
            ]
            spec["incidents"] = []
    crews = spec["forces"].get("repair_crews", [])
    count = int(v["repair_crews"])
    if count != len(crews):
        home = crews[0]["at"] if crews else districts[0]
        spec["forces"]["repair_crews"] = [
            {"id": f"crew_{i + 1}", "at": crews[i]["at"] if i < len(crews) else home}
            for i in range(count)
        ]


def _edge(base: list[list[int]], count: int, size: tuple[int, int]) -> list[list[int]]:
    """count entry cells: the template's own, then the nearest along its edge."""
    width, height = size
    xs = {p[0] for p in base}
    ys = {p[1] for p in base}
    if len(xs) == 1 and next(iter(xs)) in (0, width - 1):
        line = [[base[0][0], y] for y in range(height)]
    elif len(ys) == 1 and next(iter(ys)) in (0, height - 1):
        line = [[x, base[0][1]] for x in range(width)]
    else:
        line = [
            [x, y]
            for y in range(height)
            for x in range(width)
            if x in (0, width - 1) or y in (0, height - 1)
        ]
    start = base[0]
    rest = sorted(
        (c for c in line if c not in base),
        key=lambda c: (abs(c[0] - start[0]) + abs(c[1] - start[1]), c),
    )
    ordered = [list(p) for p in base] + rest
    if len(ordered) < count:
        raise GenerationError("no room on the edge for the wave")
    return ordered[:count]


def _airspace(spec: dict[str, Any], v: dict[str, Any], base: dict[str, Any]) -> None:
    spec["max_ticks"] = int(v["duration_ticks"])
    keys = ("waves", "drones_per_wave", "altitude", "first_wave_tick", "target")
    if all(v.get(k) == base.get(k) for k in keys):
        return
    threats = spec["threats"]
    interval = threats[1]["tick"] - threats[0]["tick"] if len(threats) > 1 else 8
    size = (int(spec["size"][0]), int(spec["size"][1]))
    waves = []
    for i in range(int(v["waves"])):
        tick = int(v["first_wave_tick"]) + i * interval
        if tick >= spec["max_ticks"]:
            raise GenerationError(f"wave {i + 1} would arrive after the run ends")
        model = threats[i % len(threats)]
        waves.append(
            {
                "wave": i + 1,
                "tick": tick,
                "from": _edge(model["from"], int(v["drones_per_wave"]), size),
                "target": v["target"],
                "speed": model["speed"],
                "altitude": v["altitude"],
            }
        )
    spec["threats"] = waves


def compose(
    values: dict[str, Any], site: dict[str, Any], scenario_id: str, purpose: str
) -> dict[str, Any]:
    """The site's domain spec with the values laid over it."""
    spec = template(site)
    base = template_values(site)
    full = {**base, **{k: v for k, v in values.items() if v is not None}}
    spec["scenario_id"] = scenario_id
    spec["scenario_version"] = "v0.1"
    spec["purpose"] = purpose
    spec["description"] = (
        f"Generated by SKYVAULT world generation from site {site['site_id']} "
        f"({site['template']})."
    )
    if site["domain"] == "military":
        _military(spec, site, full)
    elif site["domain"] == "city":
        _city(spec, full, base)
    else:
        _airspace(spec, full, base)
    return spec


def build(spec: dict[str, Any], domain: str) -> dict[str, Any]:
    """The compiled scenario the domain's own builder makes of spec."""
    try:
        if domain == "military":
            return build_scenario(spec, load_profiles())
        if domain == "city":
            return build_city_scenario(spec, city_rules(), load_calibration())
        return build_airspace_scenario(spec, airspace_rules())
    except (ValueError, KeyError) as error:
        raise GenerationError(f"{spec['scenario_id']}: {error}") from error


def documents(
    compiled: dict[str, Any],
    provenance: dict[str, Any],
    assumptions: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """(world contract, section 3.3 scenario, compiled form of that scenario)."""
    compiled = copy.deepcopy(compiled)
    compiled["data_provenance"] = provenance
    registry = compiled.get("assumption_registry") or {
        "scenario_id": compiled["scenario_id"],
        "assumptions": [],
    }
    registry = copy.deepcopy(registry)
    known = {a["assumption_id"] for a in registry.get("assumptions", [])}
    for assumption in assumptions.get("assumptions", []):
        if assumption["assumption_id"] not in known:
            registry.setdefault("assumptions", []).append(assumption)
    registry["critical_assumptions"] = sorted(
        set(registry.get("critical_assumptions", []))
        | set(assumptions.get("critical_assumptions", []))
    )
    compiled["assumption_registry"] = registry
    name = f"{compiled['scenario_id']}/{compiled['scenario_version']}.json"
    try:
        files = publish({name: compiled})
        world = files[f"worlds/{compiled['world_contract']['world_id']}.json"]
        scenario = files[f"scenarios/{name}"]
        again = compile_scenario(scenario, world)
    except (ValueError, KeyError) as error:
        raise GenerationError(f"{compiled['scenario_id']}: {error}") from error
    return world, scenario, again
