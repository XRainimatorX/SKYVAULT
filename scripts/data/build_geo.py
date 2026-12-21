"""Reduce the raw GIS downloads to data/geo/<site>/ and write the geo specs.

    python3 scripts/data/build_geo.py [--raw DIR]

Phase 24. For each site in data/geo/sites.json: the OpenStreetMap answer
(data/raw/osm/<site>.json, fetched by scripts/data/fetch_gis.py) is reduced
to the features a grid reads (features.json); the Terrarium tiles
(data/raw/terrain/<site>/) give the elevation at every cell centre
(elevation.json). Then the military spec's map and geo_reference are
written from them with skyvault.geo, the same functions the drift test runs
on the committed files.
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault.domains.city.geo import city_files  # noqa: E402
from skyvault.geo import (  # noqa: E402
    decode_png,
    decode_terrarium,
    features,
    sample_elevation,
)
from skyvault.geo.grid import GRID_CLASSES, GridFrame  # noqa: E402
from skyvault.geo.osm import (
    classified,  # noqa: E402
    thinned,  # noqa: E402
)
from skyvault.geo.site import city_spec, grid_spec  # noqa: E402

GEO = REPO_ROOT / "data" / "geo"


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("wrote", path.relative_to(REPO_ROOT))


def grid_site(name: str, site: dict, raw: Path) -> None:
    answer = json.loads((raw / "osm" / f"{name}.json").read_text(encoding="utf-8"))
    reduced = classified(features(answer), GRID_CLASSES)
    frame = GridFrame(tuple(site["bbox"]), site["width"], site["height"])
    zoom = int(site["elevation_zoom"])
    tiles = {}
    for path in sorted((raw / "terrain" / name).glob(f"{zoom}_*.png")):
        _, x, y = path.stem.split("_")
        tiles[(int(x), int(y))] = decode_terrarium(decode_png(path.read_bytes()))
    elevation = [
        [
            round(sample_elevation(tiles, zoom, *frame.centre(x, y)), 1)
            for x in range(frame.width)
        ]
        for y in range(frame.height)
    ]
    folder = GEO / name
    write(folder / "features.json", {
        "site": name,
        "osm_base": answer["osm3s"]["timestamp_osm_base"],
        "features": reduced,
    })  # fmt: skip
    write(folder / "elevation.json", {
        "site": name, "zoom": zoom, "metres_at_cell_centres": elevation,
    })  # fmt: skip
    spec_path = REPO_ROOT / site["spec"]
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec.update(grid_spec(name))
    write(spec_path, spec)


def slug(text: str) -> str:
    return "_".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


def network_site(name: str, site: dict, raw: Path) -> None:
    points = json.loads((raw / "osm" / f"{site['queries'][0]}.json").read_text())
    roads = json.loads((raw / "osm" / f"{site['queries'][1]}.json").read_text())
    found = features(points)
    places = [
        {"id": slug(f["tags"]["name"]), "name": f["tags"]["name"], "osm": f["osm"],
         "lat": round(f["coords"][0][0], 6), "lon": round(f["coords"][0][1], 6)}
        for f in found
        if f["tags"].get("place") in site["place_types"] and f["tags"].get("name")
    ]  # fmt: skip
    substations = [
        {"id": "sub_" + f["osm"].replace("/", "_"), "osm": f["osm"],
         "name": f["tags"].get("name", ""),
         "lat": round(f["coords"][0][0], 6), "lon": round(f["coords"][0][1], 6)}
        for f in found
        if f["tags"].get("power") == "substation"
    ]  # fmt: skip
    hospitals = [
        {"osm": f["osm"], "name": f["tags"].get("name", ""),
         "lat": round(f["coords"][0][0], 6), "lon": round(f["coords"][0][1], 6)}
        for f in found
        if f["tags"].get("amenity") == "hospital"
    ]  # fmt: skip
    lines = [
        {"osm": f["osm"], "coords": [[round(a, 5), round(b, 5)] for a, b in
                                     thinned(f["coords"], site["road_thinning_m"])]}
        for f in features(roads)
        if f["kind"] == "line"
    ]  # fmt: skip
    write(GEO / name / "features.json", {
        "site": name, "osm_base": points["osm3s"]["timestamp_osm_base"],
        "places": sorted(places, key=lambda p: p["id"]),
        "substations": sorted(substations, key=lambda s: s["id"]),
        "hospitals": sorted(hospitals, key=lambda h: h["osm"]),
        "roads": sorted(lines, key=lambda r: r["osm"]),
    })  # fmt: skip
    write(REPO_ROOT / site["spec_file"], city_spec(name))
    for path, document in city_files().items():
        write(REPO_ROOT / "data" / path, document)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=REPO_ROOT / "data" / "raw")
    args = parser.parse_args()
    sites = json.loads((GEO / "sites.json").read_text(encoding="utf-8"))["sites"]
    for name, site in sites.items():
        if site["kind"] == "grid":
            grid_site(name, site, args.raw)
        else:
            network_site(name, site, args.raw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
