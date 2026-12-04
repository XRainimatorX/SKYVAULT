"""A geo site's committed data -> the map and geo_reference of a world.

Important:
data/geo/sites.json describes each site: its bounding box, grid size, the
elevation zoom and the sources (with licences). data/geo/<site>/ holds the
reduced OpenStreetMap features and the elevation at every cell centre.
grid_spec rebuilds the terrain rows and the geo_reference from those files
alone, so a test can check the committed military spec still says what the
data says.
"""

import json
from pathlib import Path
from typing import Any

from .grid import GridFrame, terrain_rows
from .reference import geo_reference

GEO = Path(__file__).resolve().parents[3] / "data" / "geo"
MILITARY_SYMBOLS = {
    "open": ".", "road": "r", "forest": "f", "building": "B", "rubble": "x",
    "hill": "h", "rock": "^", "water": "w", "bridge": "=",
}  # fmt: skip


def load_site(name: str, root: Path = GEO) -> dict[str, Any]:
    sites: dict[str, Any] = json.loads(
        (root / "sites.json").read_text(encoding="utf-8")
    )
    site: dict[str, Any] = sites["sites"][name]
    return site


def grid_spec(name: str, root: Path = GEO) -> dict[str, Any]:
    """{map, geo_reference} of a grid site, from its committed files."""
    site = load_site(name, root)
    folder = root / name
    found = json.loads((folder / "features.json").read_text(encoding="utf-8"))
    heights = json.loads((folder / "elevation.json").read_text(encoding="utf-8"))
    frame = GridFrame(tuple(site["bbox"]), int(site["width"]), int(site["height"]))
    rows = terrain_rows(
        found["features"],
        frame,
        MILITARY_SYMBOLS,
        heights["metres_at_cell_centres"],
        site.get("slopes"),
    )
    sources = [
        dict(
            s, **({"osm_base": found["osm_base"]} if s["id"] == "openstreetmap" else {})
        )
        for s in site["sources"]
    ]
    return {
        "map": rows,
        "geo_reference": geo_reference(
            list(site["bbox"]), sources, cell_size_m=round(frame.cell_size_m(), 1)
        ),
    }


def city_spec(name: str, root: Path = GEO) -> dict[str, Any]:
    """
    The city spec of a network site, from its committed files.

    Districts are the site's places; roads link the districts the road graph
    joins, a road of more than km_per_tick kilometres taking two steps; each
    district is served by its nearest substation, backed up by the next two
    that serve others; a substation's capacity is its districts' demand times
    the site's margin. Everything OpenStreetMap does not hold (population,
    order, food, the plant, the forces) comes from the site's template and is
    listed as an assumption.
    """
    import math

    from .network import district_network
    from .reference import haversine_m

    site = load_site(name, root)
    found = json.loads((root / name / "features.json").read_text(encoding="utf-8"))
    places = {p["id"]: (p["lat"], p["lon"]) for p in found["places"]}
    built = district_network(places, [r["coords"] for r in found["roads"]])
    template = site["template"]
    km_per_tick = float(site["km_per_tick"])
    roads = [
        [a, b, 1 if km <= km_per_tick * site["detour"] else 2]
        for a, b, km in built["space_model"]["edges"]
    ]
    nearest: dict[str, str] = {}
    for district, (lat, lon) in sorted(places.items()):
        nearest[district] = min(
            sorted(found["substations"], key=lambda s: s["id"]),
            key=lambda s: haversine_m(lat, lon, s["lat"], s["lon"]),
        )["id"]
    serving = sorted(set(nearest.values()))
    position = {s["id"]: s for s in found["substations"]}
    district_population = float(template["district"]["population"])
    demand = district_population / 10_000 * float(site["demand_per_10k"])
    substations = []
    for sub in serving:
        served = sorted(d for d, s in nearest.items() if s == sub)
        here = position[sub]
        others = sorted(
            (s for s in serving if s != sub),
            key=lambda s: haversine_m(
                here["lat"], here["lon"], position[s]["lat"], position[s]["lon"]
            ),
        )
        substations.append(
            {
                "id": sub,
                "at": served[0],
                "capacity": math.ceil(
                    demand * len(served) * float(site["capacity_margin"])
                ),
                "serves": served,
                "backup": others[:2],
            }
        )
    hospitals = {nearest_place(h, places) for h in found["hospitals"]}
    districts = [
        {
            "id": d,
            "name": next(p["name"] for p in found["places"] if p["id"] == d),
            **template["district"],
            "medical": (
                template["medical_with_hospital"]
                if d in hospitals
                else template["district"]["medical"]
            ),
        }
        for d in sorted(places)
    ]
    spec = json.loads(json.dumps(site["spec"]))
    spec.update(
        {
            "districts": districts,
            "roads": roads,
            "power": {"plants": template["plants"], "substations": substations},
        }
    )
    sources = [
        dict(
            s, **({"osm_base": found["osm_base"]} if s["id"] == "openstreetmap" else {})
        )
        for s in site["sources"]
    ]
    spec["world"]["geo_reference"] = geo_reference(
        list(site["bbox"]),
        sources,
        node_coordinates={d: list(places[d]) for d in places},
    )
    return spec


def nearest_place(point: dict[str, Any], places: dict[str, tuple[float, float]]) -> str:
    from .reference import haversine_m

    return min(
        sorted(places),
        key=lambda d: haversine_m(point["lat"], point["lon"], *places[d]),
    )
