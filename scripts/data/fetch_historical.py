"""Download the raw historical datasets into data/raw/ (not committed).

    python3 scripts/data/fetch_historical.py [--only cdb90 ...]

Every source here is public and fetched the way its publisher offers it;
nothing works around an access restriction (www.eia.gov refuses automated
requests, so OE-417 comes from its Zenodo republication). The reduced
records are written by extract_historical.py.
"""

import argparse
import json
import subprocess  # nosec B404 - git clone of a public repository
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW = REPO_ROOT / "data" / "raw"

CDB90_REPO = "https://github.com/jrnold/CDB90.git"
UCDP_ZIP = "https://ucdp.uu.se/downloads/ged/ged261-csv.zip"
FEMA_API = (
    "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
    "?$filter=incidentBeginDate%20ge%20%272011-01-01%27&$top=10000&$skip={skip}"
)
NOAA_FILE = (
    "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
    "StormEvents_details-ftp_v1.0_d2021_c20261119.csv.gz"
)
OE417_RECORD = (
    "https://zenodo.org/api/records/15507759/files/{year}_Annual_Summary.xls/content"
)


def get(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as response:  # nosec B310
        path.write_bytes(response.read())
    print("fetched", path.relative_to(REPO_ROOT))


def cdb90() -> None:
    target = RAW / "cdb90"
    if not target.exists():
        subprocess.run(  # nosec B603 B607
            ["git", "clone", "--depth", "1", CDB90_REPO, str(target)], check=True
        )
    print("cdb90 at", target.relative_to(REPO_ROOT))


def ucdp_ged() -> None:
    archive = RAW / "ucdp_ged" / "ged261-csv.zip"
    get(UCDP_ZIP, archive)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(archive.parent)


def fema_declarations() -> None:
    rows: list[dict] = []
    skip = 0
    while True:
        with urllib.request.urlopen(
            FEMA_API.format(skip=skip), timeout=300
        ) as r:  # nosec B310
            page = json.loads(r.read())["DisasterDeclarationsSummaries"]
        rows += page
        if len(page) < 10000:
            break
        skip += 10000
    path = RAW / "fema_declarations" / "declarations_2011.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    print("fetched", len(rows), "declaration rows")


def noaa_storm_events() -> None:
    get(NOAA_FILE, RAW / "noaa_storm_events" / NOAA_FILE.rsplit("/", 1)[1])


def oe417() -> None:
    for year in range(2011, 2024):
        get(
            OE417_RECORD.format(year=year), RAW / "oe417" / f"{year}_Annual_Summary.xls"
        )


FETCH = {
    "cdb90": cdb90,
    "ucdp_ged": ucdp_ged,
    "fema_declarations": fema_declarations,
    "noaa_storm_events": noaa_storm_events,
    "oe417": oe417,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--only", nargs="*", choices=sorted(FETCH), default=sorted(FETCH)
    )
    args = parser.parse_args()
    for name in args.only:
        FETCH[name]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
