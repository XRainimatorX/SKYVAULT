"""Phase 24: the pure reductions turn raw rows into exactly the committed records."""

import csv
import json
from pathlib import Path

from skyvault.history import extract, load

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "historical"


def raw_csv(name: str) -> list[dict[str, str]]:
    with (FIXTURES / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def as_csv_strings(rows: list[dict]) -> list[dict[str, str]]:
    """What a CSV round trip makes of a reduced row."""
    return [{key: str(value) for key, value in row.items()} for row in rows]


def committed(name: str, keep) -> list[dict[str, str]]:
    return [row for row in load(name)["records"] if keep(row)]


def test_cdb90_battles_reduce_to_their_committed_rows():
    reduced = extract.cdb90(raw_csv("cdb90_battles.csv"), raw_csv("cdb90_terrain.csv"))
    ids = {str(row["isqno"]) for row in reduced}
    assert ids == {"1", "2", "31", "101", "331", "600"}
    assert as_csv_strings(reduced) == committed("cdb90", lambda r: r["isqno"] in ids)


def test_ucdp_events_of_a_country_sum_to_its_committed_rows():
    reduced = extract.ucdp_ged(raw_csv("ucdp_events.csv"))
    assert sum(row["events"] for row in reduced) == 5
    assert as_csv_strings(reduced) == committed(
        "ucdp_ged", lambda r: r["country"] == "Paraguay"
    )


def test_fema_area_rows_fold_into_one_row_per_declaration():
    rows = json.loads((FIXTURES / "fema_summaries.json").read_text())
    reduced = extract.fema_declarations(rows)
    numbers = {row["disaster_number"] for row in reduced}
    assert numbers == {4559, 4611}
    ida = next(row for row in reduced if row["disaster_number"] == 4611)
    assert ida["areas"] == sum(r["disasterNumber"] == 4611 for r in rows)
    assert (ida["incident_begin"], ida["declaration_date"]) == (
        "2021-08-26",
        "2021-08-29",
    )
    assert ida["declaration_days"] == 3
    assert as_csv_strings(reduced) == committed(
        "fema_declarations", lambda r: int(r["disaster_number"]) in numbers
    )


def test_noaa_events_keep_duration_and_damage():
    reduced = extract.noaa_storm_events(raw_csv("noaa_details.csv"))
    ids = {row["event_id"] for row in reduced}
    assert len(ids) == 6
    assert as_csv_strings(reduced) == committed(
        "noaa_storm_events", lambda r: int(r["event_id"]) in ids
    )


def test_oe417_rows_get_their_hours():
    rows = json.loads((FIXTURES / "oe417_2021_rows.json").read_text())
    reduced = extract.oe417(rows, 2021)
    began = {row["began"] for row in reduced}
    restored = next(r for r in reduced if r["began"] == "2021-08-29T18:00")
    # 08/29 18:00 to 09/03 13:41
    assert restored["hours"] == round((4 * 24 + 19 + 41 / 60), 2)
    assert restored["customers"] == "91315"
    unknown = [r for r in reduced if r["restored"] == ""]
    assert unknown and all(r["hours"] == "" for r in unknown)
    assert as_csv_strings(reduced) == committed(
        "oe417",
        lambda r: r["year"] == "2021"
        and r["began"] in began
        and "Louisiana" in r["area"],
    )


def test_damage_figures_and_missing_numbers():
    assert extract.damage_dollars("1.50M") == 1_500_000
    assert extract.damage_dollars("40.00K") == 40_000
    assert extract.damage_dollars("1.00B") == 1_000_000_000
    assert extract.damage_dollars("") == ""
    assert extract._number("Unknown") == ""
    assert extract._number("1,234") == "1234"
    assert extract._number(2.5) == "2.5"
