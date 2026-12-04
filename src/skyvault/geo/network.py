"""Places, roads and facilities -> a district_network space_model.

Important:
Districts are named places (OSM place=suburb / neighbourhood / quarter);
facilities (substations, hospitals, depots) join the network at their
nearest district. Two districts are linked when the road graph joins them
without passing nearer to a third district first: each road vertex belongs
to its nearest district, and an edge of the road graph between vertices of
two districts links them. An edge's weight is the straight distance between
the two districts in kilometres times the detour factor, rounded to 0.01.
"""

from typing import Any

from .reference import haversine_m

DETOUR = 1.3  # road distance over straight distance in cities (assumption)


def _nearest(point: tuple[float, float], places: dict[str, tuple[float, float]]) -> str:
    return min(
        sorted(places),
        key=lambda name: haversine_m(point[0], point[1], *places[name]),
    )


def district_network(
    places: dict[str, tuple[float, float]],
    roads: list[list[list[float]]],
    facilities: dict[str, tuple[str, tuple[float, float]]] | None = None,
    detour: float = DETOUR,
) -> dict[str, Any]:
    """
    {space_model, district_of, coordinates}: places maps district id to
    (lat, lon); roads are polylines of [lat, lon]; facilities maps id to
    (kind, (lat, lon)). The space_model is a district_network with units
    district plus each facility kind.
    """
    if len(places) < 2:
        raise ValueError("a district network needs at least two districts")
    links: set[tuple[str, str]] = set()
    owner_cache: dict[tuple[float, float], str] = {}

    def owner(lat: float, lon: float) -> str:
        key = (round(lat, 6), round(lon, 6))
        if key not in owner_cache:
            owner_cache[key] = _nearest(key, places)
        return owner_cache[key]

    for line in roads:
        for a, b in zip(line, line[1:], strict=False):
            da, db = owner(a[0], a[1]), owner(b[0], b[1])
            if da != db:
                links.add((min(da, db), max(da, db)))
    edges: list[list[Any]] = []
    for left, right in sorted(links):
        km = haversine_m(*places[left], *places[right]) / 1000 * detour
        edges.append([left, right, max(0.01, round(km, 2))])
    nodes = sorted(places)
    node_units = {name: "district" for name in nodes}
    district_of: dict[str, str] = {}
    coordinates = {name: list(places[name]) for name in nodes}
    kinds = {"district"}
    for facility, (kind, point) in sorted((facilities or {}).items()):
        home = _nearest(point, places)
        district_of[facility] = home
        nodes.append(facility)
        node_units[facility] = kind
        kinds.add(kind)
        coordinates[facility] = list(point)
        edges.append(
            [
                facility,
                home,
                max(0.01, round(haversine_m(*point, *places[home]) / 1000 * detour, 2)),
            ]
        )
    return {
        "space_model": {
            "type": "district_network",
            "nodes": nodes,
            "edges": edges,
            "units": sorted(kinds),
            "node_units": node_units,
        },
        "district_of": district_of,
        "coordinates": coordinates,
    }
