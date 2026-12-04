"""Where a space is on Earth, and distances on it."""

import math
from typing import Any

EARTH_RADIUS_M = 6_371_008.8


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def geo_reference(
    bbox: list[float],
    sources: list[dict[str, Any]],
    cell_size_m: float | None = None,
    node_coordinates: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """
    The space_model's geo_reference: WGS 84 bounding box [south, west, north,
    east], the cell size of a grid (cell [0, 0] is the north-west corner, x
    grows east, y south) or each node's [lat, lon] for a network, and the
    sources the space was built from.
    """
    south, west, north, east = (float(v) for v in bbox)
    if not (south < north and west < east):
        raise ValueError(f"bbox {bbox} is not [south, west, north, east]")
    reference: dict[str, Any] = {
        "crs": "EPSG:4326",
        "bbox": [south, west, north, east],
        "sources": [dict(s) for s in sources],
    }
    if cell_size_m is not None:
        reference["cell_size_m"] = float(cell_size_m)
        reference["origin"] = "north_west"
    if node_coordinates is not None:
        reference["node_coordinates"] = {
            node: [round(float(lat), 6), round(float(lon), 6)]
            for node, (lat, lon) in sorted(node_coordinates.items())
        }
    return reference
