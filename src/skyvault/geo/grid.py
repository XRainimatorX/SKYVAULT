"""Features and elevation -> the terrain rows of a grid world.

Important:
Each cell is sampled at samples x samples points; an area class covers the
cell when it holds most of them (water, then building, then forest, the
first with a majority wins). Lines (roads, rivers) mark every cell they
pass through; a road over a river cell is a bridge. Open cells steeper than
the rules' slopes become hill or rock, measured between neighbouring cell
centres. Unclassified ground is open.
"""

import math
from dataclasses import dataclass
from typing import Any

from .reference import haversine_m

# default classification of OSM tags, written as (key, value) -> class
AREA_CLASSES = {
    "water": [("natural", "water"), ("water", "*"), ("landuse", "reservoir"),
              ("waterway", "riverbank")],
    "building": [("building", "*")],
    "forest": [("landuse", "forest"), ("natural", "wood")],
}  # fmt: skip
# roads vehicles use; footways, paths, tracks and steps are not roads
ROAD_TYPES = (
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "motorway_link", "trunk_link", "primary_link",
    "secondary_link", "tertiary_link",
)  # fmt: skip
LINE_CLASSES = {
    "road": [("highway", kind) for kind in ROAD_TYPES],
    "water": [("waterway", "river"), ("waterway", "canal")],
}
DEFAULT_SLOPES = {"hill": 0.08, "rock": 0.35}  # rise over run between cell centres


@dataclass(frozen=True)
class GridFrame:
    """A width x height grid over a [south, west, north, east] box, north-west first."""

    bbox: tuple[float, float, float, float]
    width: int
    height: int

    def point(self, fx: float, fy: float) -> tuple[float, float]:
        """(lat, lon) at fractional cell coordinates (0, 0 = north-west corner)."""
        south, west, north, east = self.bbox
        lon = west + (east - west) * fx / self.width
        lat = north - (north - south) * fy / self.height
        return lat, lon

    def centre(self, x: int, y: int) -> tuple[float, float]:
        return self.point(x + 0.5, y + 0.5)

    def cell_of(self, lat: float, lon: float) -> tuple[int, int] | None:
        south, west, north, east = self.bbox
        if not (south <= lat <= north and west <= lon <= east):
            return None
        x = min(self.width - 1, int((lon - west) / (east - west) * self.width))
        y = min(self.height - 1, int((north - lat) / (north - south) * self.height))
        return x, y

    def cell_size_m(self) -> float:
        """Mean edge of a cell in metres (east-west and north-south averaged)."""
        south, west, north, east = self.bbox
        mid = (south + north) / 2
        ew = haversine_m(mid, west, mid, east) / self.width
        ns = haversine_m(south, west, north, west) / self.height
        return (ew + ns) / 2


def matches(tags: dict[str, str], rules: list[tuple[str, str]]) -> bool:
    return any(k in tags and (v == "*" or tags[k] == v) for k, v in rules)


def class_of(feature: dict[str, Any], classes: dict[str, list]) -> str | None:
    """A reduced feature's class, or the first class its tags match."""
    if "class" in feature:
        return str(feature["class"])
    for name, rules in classes.items():
        if matches(feature["tags"], rules):
            return name
    return None


# every class a grid reads, for osm.classified: areas first, then lines
GRID_CLASSES: dict[str, list[tuple[str, str]]] = {}


def inside(lat: float, lon: float, ring: list[list[float]]) -> bool:
    """Ray casting on [lat, lon] pairs (fine at city scale)."""
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if (yi > lat) != (yj > lat):
            cross = xi + (lat - yi) * (xj - xi) / (yj - yi)
            if lon < cross:
                hit = not hit
        j = i
    return hit


def _bounds(coords: list[list[float]]) -> tuple[float, float, float, float]:
    lats, lons = [c[0] for c in coords], [c[1] for c in coords]
    return min(lats), min(lons), max(lats), max(lons)


def _line_cells(frame: GridFrame, coords: list[list[float]]) -> set[tuple[int, int]]:
    south, west, north, east = frame.bbox
    step_lat = (north - south) / frame.height / 4
    step_lon = (east - west) / frame.width / 4
    cells: set[tuple[int, int]] = set()
    for (a_lat, a_lon), (b_lat, b_lon) in zip(coords, coords[1:], strict=False):
        n = max(
            1,
            math.ceil(
                max(abs(b_lat - a_lat) / step_lat, abs(b_lon - a_lon) / step_lon)
            ),
        )
        for k in range(n + 1):
            t = k / n
            cell = frame.cell_of(
                a_lat + (b_lat - a_lat) * t, a_lon + (b_lon - a_lon) * t
            )
            if cell is not None:
                cells.add(cell)
    return cells


def terrain_rows(
    features: list[dict[str, Any]],
    frame: GridFrame,
    symbols: dict[str, str],
    elevation: list[list[float]] | None = None,
    slopes: dict[str, float] | None = None,
    samples: int = 3,
) -> list[str]:
    """
    Rows of terrain symbols (symbols maps a terrain name to its symbol).

    elevation, when given, is metres at each cell centre ([y][x]); slopes
    gives the rise over run at which open ground becomes hill and rock.
    """
    width, height = frame.width, frame.height
    names = [["open"] * width for _ in range(height)]
    areas = {name: [] for name in AREA_CLASSES}  # type: dict[str, list[Any]]
    for feature in features:
        if feature["kind"] != "area":
            continue
        name = class_of(feature, AREA_CLASSES)
        if name in areas:
            areas[name].append((_bounds(feature["coords"]), feature["coords"]))
    points = [(i + 0.5) / samples for i in range(samples)]
    need = samples * samples / 2
    for y in range(height):
        for x in range(width):
            for name in ("water", "building", "forest"):
                count = 0
                for fy in points:
                    for fx in points:
                        lat, lon = frame.point(x + fx, y + fy)
                        if any(
                            b[0] <= lat <= b[2]
                            and b[1] <= lon <= b[3]
                            and inside(lat, lon, ring)
                            for b, ring in areas[name]
                        ):
                            count += 1
                if count > need:
                    names[y][x] = name
                    break
    roads: set[tuple[int, int]] = set()
    rivers: set[tuple[int, int]] = set()
    for feature in features:
        if feature["kind"] != "line":
            continue
        name = class_of(
            feature, {"road": LINE_CLASSES["road"], "river": LINE_CLASSES["water"]}
        )
        if name == "road":
            roads |= _line_cells(frame, feature["coords"])
        elif name == "river":
            rivers |= _line_cells(frame, feature["coords"])
    for x, y in rivers:
        names[y][x] = "water"
    for x, y in roads:
        if names[y][x] == "water":
            names[y][x] = "bridge"
        elif names[y][x] in ("open", "forest"):
            names[y][x] = "road"
    if elevation is not None:
        limits = {**DEFAULT_SLOPES, **(slopes or {})}
        size = frame.cell_size_m()
        for y in range(height):
            for x in range(width):
                if names[y][x] not in ("open", "forest"):
                    continue
                here = elevation[y][x]
                rise = max(
                    abs(elevation[ny][nx] - here)
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                    if 0 <= nx < width and 0 <= ny < height
                )
                slope = rise / size
                if slope >= limits["rock"]:
                    names[y][x] = "rock"
                elif slope >= limits["hill"] and names[y][x] == "open":
                    names[y][x] = "hill"
    return ["".join(symbols[name] for name in row) for row in names]


GRID_CLASSES.update(AREA_CLASSES)
GRID_CLASSES.update({"road": LINE_CLASSES["road"], "river": LINE_CLASSES["water"]})
