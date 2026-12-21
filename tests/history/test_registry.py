"""Phase 24: every historical dataset is what its dataset.json says and cites itself."""

import json
import shutil
from pathlib import Path

import pytest

from skyvault.history import (
    DATASETS,
    HISTORICAL,
    dataset_problems,
    list_datasets,
    load,
    provenance_source,
)


def test_the_five_datasets_are_present_and_sound():
    assert list_datasets() == sorted(DATASETS)
    for name in DATASETS:
        assert dataset_problems(name) == [], name


@pytest.mark.parametrize("name", DATASETS)
def test_each_dataset_names_licence_source_and_retrieval(name):
    meta = load(name)["dataset"]
    assert meta["license"] and meta["source_url"].startswith("https://")
    assert meta["retrieved"] == "2026-12-04"
    assert meta["records"] > 0


@pytest.mark.parametrize("name", DATASETS)
def test_each_dataset_is_cited_as_a_historical_record(name):
    source = provenance_source(name)
    assert source["source_type"] == "historical_record"
    assert 0 < source["confidence"] <= 1
    provenance = load(name)["provenance"]
    assert provenance["reliability_notes"] and provenance["missing_data"]


def test_known_values_survive_the_reduction():
    battles = {r["isqno"]: r for r in load("cdb90")["records"]}
    fleurus = battles["101"]
    assert (fleurus["name"], fleurus["attacker_str"], fleurus["defender_cas"]) == (
        "FLEURUS",
        "46000",
        "7000",
    )
    assert fleurus["wina"] == "-1" and fleurus["post1"] == "HD"
    storms = load("noaa_storm_events")["records"]
    orleans = [
        r
        for r in storms
        if r["cz_name"] == "WESTERN ORLEANS PARISH"
        and r["event_type"] == "Hurricane (Typhoon)"
    ]
    assert [(r["begin"], r["damage_property_usd"]) for r in orleans] == [
        ("2021-08-29T06:00", "500000000")
    ]


def copy_dataset(tmp_path: Path, name: str) -> Path:
    shutil.copytree(HISTORICAL / name, tmp_path / name)
    return tmp_path


def test_a_changed_record_is_caught(tmp_path):
    root = copy_dataset(tmp_path, "cdb90")
    records = root / "cdb90" / "records.csv"
    records.write_text(records.read_text().replace("FLEURUS", "FLEURUX"))
    assert dataset_problems("cdb90", root) == ["cdb90: records.csv sha256 differs"]
    with pytest.raises(ValueError, match="sha256 differs"):
        load("cdb90", root)


def test_a_wrong_row_count_and_columns_are_caught(tmp_path):
    root = copy_dataset(tmp_path, "oe417")
    meta_path = root / "oe417" / "dataset.json"
    meta = json.loads(meta_path.read_text())
    meta["records"] += 1
    meta["columns"] = meta["columns"][:-1]
    meta_path.write_text(json.dumps(meta))
    assert dataset_problems("oe417", root) == [
        "oe417: columns differ from dataset.json",
        f"oe417: {meta['records'] - 1} records, dataset.json says {meta['records']}",
    ]


def test_provenance_that_does_not_cite_the_dataset_is_caught(tmp_path):
    root = copy_dataset(tmp_path, "fema_declarations")
    path = root / "fema_declarations" / "provenance.json"
    provenance = json.loads(path.read_text())
    provenance["sources"][0]["source_id"] = "somewhere_else"
    provenance["sources"][0]["source_type"] = "manual_input"
    path.write_text(json.dumps(provenance))
    assert dataset_problems("fema_declarations", root) == [
        "fema_declarations: provenance sources are ['manual_input']",
        "fema_declarations: provenance does not cite the dataset itself",
    ]


def test_an_unknown_or_incomplete_folder_is_reported(tmp_path):
    (tmp_path / "rumours").mkdir()
    (tmp_path / "rumours" / "dataset.json").write_text("{}")
    problems = dataset_problems("rumours", tmp_path)
    assert problems == [
        "rumours: not a known dataset",
        "rumours: provenance.json is missing",
    ]
