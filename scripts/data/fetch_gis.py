"""Download the raw GIS data of every site into data/raw/ (not committed).

    python3 scripts/data/fetch_gis.py [--only gettysburg ...]

Phase 24. OpenStreetMap through the Overpass API with the queries in
data/geo/queries/ (one request per query, retried with a pause when the
server is busy: Overpass instances ask for light use), and Terrarium
elevation tiles from AWS Terrain Tiles for grid sites. Then
scripts/data/build_geo.py reduces them.
"""

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault.geo.elevation import tiles_for  # noqa: E402

GEO = REPO_ROOT / "data" / "geo"
RAW = REPO_ROOT / "data" / "raw"
OVERPASS = "https://overpass.kumi.systems/api/interpreter"
TILES = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"


def overpass(query: str, target: Path, tries: int = 12) -> None:
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(1, tries + 1):
        with urllib.request.urlopen(
            OVERPASS, body, timeout=240
        ) as response:  # nosec B310
            data = response.read()
        if data.lstrip().startswith(b"{"):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print("fetched", target.relative_to(REPO_ROOT))
            return
        print(f"  busy (try {attempt}), waiting")
        time.sleep(30)
    raise RuntimeError(f"Overpass gave no answer for {target.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    sites = json.loads((GEO / "sites.json").read_text(encoding="utf-8"))["sites"]
    for name, site in sites.items():
        if args.only and name not in args.only:
            continue
        for query in site["queries"]:
            text = (GEO / "queries" / f"{query}.overpassql").read_text(encoding="utf-8")
            overpass(text, RAW / "osm" / f"{query}.json")
        if site["kind"] == "grid":
            zoom = int(site["elevation_zoom"])
            for x, y in tiles_for(site["bbox"], zoom):
                path = RAW / "terrain" / name / f"{zoom}_{x}_{y}.png"
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    url = TILES.format(z=zoom, x=x, y=y)
                    with urllib.request.urlopen(
                        url, timeout=60
                    ) as response:  # nosec B310
                        path.write_bytes(response.read())
            print("tiles for", name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
