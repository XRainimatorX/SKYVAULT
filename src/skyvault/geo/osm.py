"""Overpass JSON -> features.

Important:
An Overpass answer with `out geom` (or `out center`) carries coordinates on
every element. A node becomes a point; a way becomes a line, or an area
when it is closed and its tags make it one (building, landuse, natural,
water, leisure, amenity, area=yes); a multipolygon relation becomes an
area per outer member. Features keep their OSM type and id for citation.
"""

from typing import Any

AREA_KEYS = ("building", "landuse", "natural", "water", "leisure", "amenity", "place")


def _is_area(tags: dict[str, str], closed: bool) -> bool:
    if not closed:
        return False
    if tags.get("area") == "no":
        return False
    if tags.get("area") == "yes":
        return True
    return any(key in tags for key in AREA_KEYS) and "highway" not in tags


def features(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """
    [{osm, kind: point | line | area, tags, coords: [[lat, lon], ...]}],
    sorted by OSM type and id. Elements without coordinates are skipped.
    """
    out: list[dict[str, Any]] = []
    for element in answer.get("elements", []):
        kind, tags = element.get("type"), dict(element.get("tags", {}))
        osm = f"{kind}/{element.get('id')}"
        if kind == "node" and "lat" in element:
            out.append(
                {"osm": osm, "kind": "point", "tags": tags,
                 "coords": [[element["lat"], element["lon"]]]}
            )  # fmt: skip
        elif kind == "way" and element.get("geometry"):
            coords = [[p["lat"], p["lon"]] for p in element["geometry"]]
            closed = len(coords) > 3 and coords[0] == coords[-1]
            out.append(
                {"osm": osm, "kind": "area" if _is_area(tags, closed) else "line",
                 "tags": tags, "coords": coords}
            )  # fmt: skip
        elif kind == "way" and "center" in element:
            centre = element["center"]
            out.append(
                {"osm": osm, "kind": "point", "tags": tags,
                 "coords": [[centre["lat"], centre["lon"]]]}
            )  # fmt: skip
        elif kind == "relation" and tags.get("type") == "multipolygon":
            for index, member in enumerate(element.get("members", [])):
                if member.get("role") != "outer" or not member.get("geometry"):
                    continue
                coords = [[p["lat"], p["lon"]] for p in member["geometry"]]
                if len(coords) > 3 and coords[0] == coords[-1]:
                    out.append(
                        {"osm": f"{osm}#{index}", "kind": "area", "tags": tags,
                         "coords": coords}
                    )  # fmt: skip
        elif kind == "relation" and "center" in element:
            centre = element["center"]
            out.append(
                {"osm": osm, "kind": "point", "tags": tags,
                 "coords": [[centre["lat"], centre["lon"]]]}
            )  # fmt: skip
    return sorted(out, key=lambda f: (f["osm"].split("/")[0], f["osm"]))


def classified(features: list[dict[str, Any]], classes: dict[str, list]) -> list[dict]:
    """
    The features a grid or network uses, reduced for committing: each keeps
    its OSM id, kind, the class it falls in and coordinates rounded to six
    decimals (about 0.1 m); its other tags are dropped. classes maps a class
    name to (key, value) rules, value "*" for any; the first match wins.
    """
    out = []
    for feature in features:
        tags = feature["tags"]
        for name, rules in classes.items():
            if any(k in tags and (v == "*" or tags[k] == v) for k, v in rules):
                out.append(
                    {
                        "osm": feature["osm"],
                        "kind": feature["kind"],
                        "class": name,
                        "coords": [
                            [round(a, 6), round(b, 6)] for a, b in feature["coords"]
                        ],
                    }
                )
                break
    return out


def thinned(coords: list[list[float]], metres: float) -> list[list[float]]:
    """A polyline keeping its ends and each vertex `metres` from the last kept."""
    from .reference import haversine_m

    if len(coords) <= 2:
        return [list(c) for c in coords]
    kept = [list(coords[0])]
    for point in coords[1:-1]:
        if haversine_m(kept[-1][0], kept[-1][1], point[0], point[1]) >= metres:
            kept.append(list(point))
    kept.append(list(coords[-1]))
    return kept
