"""Reduce the raw downloads in data/raw/ to data/historical/<dataset>/.

    python3 scripts/data/extract_historical.py [--only cdb90 ...] [--raw DIR]

Writes the records CSV, dataset.json (with the records' sha256) and the
section 11.3 provenance.json of each dataset. The reductions themselves are
the pure functions in skyvault.history.extract; reading spreadsheets needs
xlrd (OE-417), which only this script uses.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_PATH = REPO_ROOT / "src"
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from skyvault.contracts.provenance import validate_data_provenance  # noqa: E402
from skyvault.history import extract  # noqa: E402

OUT = REPO_ROOT / "data" / "historical"
RETRIEVED = "2026-12-04"

# title, publisher, licence, source, version, reduction, confidence, notes and
# missing data of each dataset; "columns" names the column list in extract
SOURCES: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).with_name("historical_sources.json")).read_text(encoding="utf-8")
)
for _source in SOURCES.values():
    _source["columns"] = getattr(extract, _source["columns"])


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def reduce(name: str, raw: Path) -> list[dict[str, Any]]:
    if name == "cdb90":
        data = raw / "cdb90" / "data"
        return extract.cdb90(
            read_csv(data / "flat" / "battles.csv"),
            read_csv(data / "relational" / "terrain.csv"),
        )
    if name == "ucdp_ged":
        path = raw / "ucdp_ged" / "GEDEvent_v26_1.csv"
        return extract.ucdp_ged(read_csv(path))
    if name == "fema_declarations":
        rows = json.loads(
            (raw / "fema_declarations" / "declarations_2011.json").read_text()
        )
        return extract.fema_declarations(rows)
    if name == "noaa_storm_events":
        path = next(
            (raw / "noaa_storm_events").glob("StormEvents_details*d2021*.csv.gz")
        )
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            return extract.noaa_storm_events(csv.DictReader(handle))
    if name == "oe417":
        import xlrd  # only this script reads spreadsheets

        rows: list[dict[str, Any]] = []
        for year in range(2011, 2024):
            book = xlrd.open_workbook(str(raw / "oe417" / f"{year}_Annual_Summary.xls"))
            sheet = book.sheet_by_index(0)
            header = [" ".join(str(c).split()) for c in sheet.row_values(1)]
            table = []
            for index in range(2, sheet.nrows):
                values = [
                    _cell(sheet.cell(index, col), book.datemode)
                    for col in range(sheet.ncols)
                ]
                table.append(dict(zip(header, values, strict=False)))
            rows += extract.oe417(table, year)
        return rows
    raise ValueError(name)


def _cell(cell: Any, datemode: int) -> Any:
    import xlrd

    if cell.ctype == xlrd.XL_CELL_DATE:
        value = xlrd.xldate_as_datetime(cell.value, datemode)
        return (
            value.strftime("%m/%d/%Y")
            if cell.value >= 1
            else value.strftime("%H:%M:%S")
        )
    return cell.value


def write_dataset(name: str, rows: list[dict[str, Any]]) -> None:
    source = SOURCES[name]
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    records = folder / "records.csv"
    write_csv(records, source["columns"], rows)
    meta = {
        "dataset_id": name,
        "title": source["title"],
        "publisher": source["publisher"],
        "license": source["license"],
        "source_url": source["source_url"],
        "retrieved": RETRIEVED,
        "version": source["version"],
        "records_file": "records.csv",
        "records": len(rows),
        "sha256": hashlib.sha256(records.read_bytes()).hexdigest(),
        "columns": source["columns"],
        "reduction": source["reduction"],
        "extracted_by": "scripts/data/extract_historical.py",
    }
    provenance = validate_data_provenance(
        {
            "scenario_id": None,
            "sources": [
                {
                    "source_id": name,
                    "source_type": "historical_record",
                    "timestamp": RETRIEVED,
                    "confidence": source["confidence"],
                    "version": source["version"],
                    "modified_by": "scripts/data/extract_historical.py",
                }
            ],
            "timestamps": {"retrieved": RETRIEVED},
            "confidence": {name: source["confidence"]},
            "modified_by": "scripts/data/extract_historical.py",
            "input_version": source["version"],
            "reliability_notes": source["reliability_notes"],
            "missing_data": source["missing_data"],
        }
    )
    for path, data in (("dataset.json", meta), ("provenance.json", provenance)):
        (folder / path).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print(f"{name}: {len(rows)} records")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--only", nargs="*", choices=sorted(SOURCES), default=sorted(SOURCES)
    )
    parser.add_argument("--raw", type=Path, default=REPO_ROOT / "data" / "raw")
    args = parser.parse_args()
    for name in args.only:
        write_dataset(name, reduce(name, args.raw))
    return 0


if __name__ == "__main__":
    sys.exit(main())
