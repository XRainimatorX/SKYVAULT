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
