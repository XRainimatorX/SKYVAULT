"""Read a historical dataset, check it is what its dataset.json says, and cite it."""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from ..contracts.provenance import validate_data_provenance

HISTORICAL = Path(__file__).resolve().parents[3] / "data" / "historical"

# The datasets Phase 24 brought in; a dataset folder not named here is
# reported by dataset_problems instead of being read silently
DATASETS = ("cdb90", "ucdp_ged", "fema_declarations", "noaa_storm_events", "oe417")

REQUIRED = (
    "dataset_id",
    "title",
    "publisher",
    "license",
    "source_url",
    "retrieved",
    "version",
    "records_file",
    "records",
    "sha256",
    "columns",
    "reduction",
)


def _read_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def list_datasets(root: Path = HISTORICAL) -> list[str]:
    """The dataset folders present, by name."""
    return sorted(p.name for p in root.iterdir() if (p / "dataset.json").exists())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dataset_problems(dataset_id: str, root: Path = HISTORICAL) -> list[str]:
    """
    Everything wrong with one dataset folder; [] when it is sound.

    Checks that dataset.json has every required field and names this folder,
    that the records file exists with the recorded sha256, row count and
    columns, and that provenance.json is a valid section 11.3 record citing
    the dataset as a historical_record or external_data source.
    """
    folder = root / dataset_id
    problems: list[str] = []
    if dataset_id not in DATASETS:
        problems.append(f"{dataset_id}: not a known dataset")
    meta_path, provenance_path = folder / "dataset.json", folder / "provenance.json"
    for path in (meta_path, provenance_path):
        if not path.exists():
            problems.append(f"{dataset_id}: {path.name} is missing")
    if problems:
        return problems
    meta = _read_json(meta_path)
    missing = [key for key in REQUIRED if key not in meta]
    if missing:
        problems.append(f"{dataset_id}: dataset.json lacks {missing}")
        return problems
    if meta["dataset_id"] != dataset_id:
        problems.append(f"{dataset_id}: dataset.json names {meta['dataset_id']!r}")
    records = folder / meta["records_file"]
    if not records.exists():
        problems.append(f"{dataset_id}: {meta['records_file']} is missing")
    else:
        if sha256_of(records) != meta["sha256"]:
            problems.append(f"{dataset_id}: {meta['records_file']} sha256 differs")
        header, rows = _read_csv(records)
        if header != meta["columns"]:
            problems.append(f"{dataset_id}: columns differ from dataset.json")
        if len(rows) != meta["records"]:
            problems.append(
                f"{dataset_id}: {len(rows)} records, "
                f"dataset.json says {meta['records']}"
            )
    try:
        provenance = validate_data_provenance(_read_json(provenance_path))
    except ValueError as error:
        problems.append(f"{dataset_id}: provenance.json is invalid: {error}")
        return problems
    kinds = {s["source_type"] for s in provenance["sources"]}
    ids = {s["source_id"] for s in provenance["sources"]}
    if not kinds or not kinds <= {"historical_record", "external_data"}:
        problems.append(f"{dataset_id}: provenance sources are {sorted(kinds)}")
    if dataset_id not in ids:
        problems.append(f"{dataset_id}: provenance does not cite the dataset itself")
    return problems


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def load(dataset_id: str, root: Path = HISTORICAL) -> dict[str, Any]:
    """
    {dataset, provenance, records} of a sound dataset; records are dicts of
    strings as the CSV holds them. Raises ValueError listing the problems
    when the folder is not sound, so nothing reads a dataset that does not
    match its own description.
    """
    problems = dataset_problems(dataset_id, root)
    if problems:
        raise ValueError("; ".join(problems))
    folder = root / dataset_id
    meta = _read_json(folder / "dataset.json")
    _, rows = _read_csv(folder / meta["records_file"])
    return {
        "dataset": meta,
        "provenance": _read_json(folder / "provenance.json"),
        "records": rows,
    }


def provenance_source(dataset_id: str, root: Path = HISTORICAL) -> dict[str, Any]:
    """The section 11.3 source that cites this dataset, for a scenario's provenance."""
    provenance = _read_json(root / dataset_id / "provenance.json")
    for source in provenance["sources"]:
        if source["source_id"] == dataset_id:
            return dict(source)
    raise ValueError(f"{dataset_id}: provenance does not cite the dataset itself")
