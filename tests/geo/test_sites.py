"""Phase 24: the real worlds say what their committed GIS data says."""

import json
from pathlib import Path

from skyvault.contracts import validate_world_contract
from skyvault.engine import SkyVaultEngine
from skyvault.geo.site import GEO, grid_spec, load_site
from skyvault.history import load
from skyvault.scenario_loader import load_scenario

REPO = Path(__file__).resolve().parents[2]


def test_the_gettysburg_spec_is_rebuilt_from_the_committed_data():
    site = load_site("gettysburg")
    spec = json.loads((REPO / site["spec"]).read_text(encoding="utf-8"))
    built = grid_spec("gettysburg")
    assert spec["map"] == built["map"]
    assert spec["geo_reference"] == built["geo_reference"]
    assert len(spec["map"]) == site["height"] and len(spec["map"][0]) == site["width"]


def test_the_site_is_the_battle_cdb90_records():
    site = load_site("gettysburg")
    battle = next(
        r
        for r in load("cdb90")["records"]
        if r["isqno"] == str(site["historical_record"]["isqno"])
    )
    assert battle["name"] == "GETTYSBURG"
    south, west, north, east = site["bbox"]
    assert south < float(battle["latitude"]) < north
    assert west < float(battle["longitude"]) < east


def test_the_real_ground_shows_in_the_map():
    rows = grid_spec("gettysburg")["map"]
    cells = "".join(rows)
    # roads, woods and the steep rocky hill in the south-east are all there
    assert {"r", "f", "h", "."} <= set(cells)
    heights = json.loads((GEO / "gettysburg" / "elevation.json").read_text())
    metres = [m for row in heights["metres_at_cell_centres"] for m in row]
    assert 130 < min(metres) < max(metres) < 200


def test_the_world_carries_its_geo_reference_and_sources():
    world = validate_world_contract(
        json.loads(
            (REPO / "data/worlds/military_gettysburg_001_world.json").read_text()
        )
    )
    geo = world["space_model"]["geo_reference"]
    assert geo["crs"] == "EPSG:4326" and geo["cell_size_m"] == 100.0
    assert [s["id"] for s in geo["sources"]] == ["openstreetmap", "aws_terrain_tiles"]
    assert all(s["license"] for s in geo["sources"])
    assert world["data_provenance"]["source_type"].endswith(
        "openstreetmap+aws_terrain_tiles"
    )


def test_the_real_world_runs_and_reproduces():
    scenario = load_scenario(REPO / "data/scenarios/military_gettysburg_001/v0.1.json")
    first = SkyVaultEngine(json.loads(json.dumps(scenario))).run()
    second = SkyVaultEngine(json.loads(json.dumps(scenario))).run()
    assert (
        first["reproducibility"]["output_hash"]
        == second["reproducibility"]["output_hash"]
    )
    assert first["final_world_state"]["space"]["type"] == "grid"


def test_a_space_without_geo_reference_is_unchanged():
    world = json.loads((REPO / "data/worlds/military_urban_001_world.json").read_text())
    assert "geo_reference" not in world["space_model"]


def test_the_new_orleans_spec_and_files_are_rebuilt_from_the_committed_data():
    from skyvault.domains.city.geo import city_files
    from skyvault.geo.site import city_spec

    site = load_site("new_orleans")
    spec = json.loads((REPO / site["spec_file"]).read_text(encoding="utf-8"))
    assert spec == city_spec("new_orleans")
    for path, document in city_files().items():
        assert (
            json.loads((REPO / "data" / path).read_text(encoding="utf-8")) == document
        )


def test_new_orleans_is_its_osm_districts_substations_and_roads():
    from skyvault.geo.site import city_spec

    spec = city_spec("new_orleans")
    found = json.loads((GEO / "new_orleans" / "features.json").read_text())
    assert len(spec["districts"]) == len(found["places"]) == 16
    served = [d for s in spec["power"]["substations"] for d in s["serves"]]
    assert sorted(served) == sorted(d["id"] for d in spec["districts"])  # each once
    osm_substations = {s["id"] for s in found["substations"]}
    assert {s["id"] for s in spec["power"]["substations"]} <= osm_substations
    linked = {d for a, b, _ in spec["roads"] for d in (a, b)}
    assert linked == {d["id"] for d in spec["districts"]}  # the road graph reaches all
    geo = spec["world"]["geo_reference"]
    assert set(geo["node_coordinates"]) == linked


def test_the_flood_is_the_noaa_storm_surge():
    site = load_site("new_orleans")
    record = site["historical_record"]
    surge = next(
        r
        for r in load("noaa_storm_events")["records"]
        if r["event_type"] == record["event_type"]
        and r["cz_name"] == record["cz_name"]
        and r["begin"] == record["begin"]
    )
    flood = site["spec"]["disasters"][0]
    assert float(surge["hours"]) == 72.0 == flood["duration"] * 6
    assert flood["district"] == "new_orleans_east"


def test_new_orleans_runs_and_the_flooded_district_goes_dark_while_it_lasts():
    from skyvault.validation.city import dark_spells

    scenario = load_scenario(REPO / "data/scenarios/geo_new_orleans_001/v0.1.json")
    package = SkyVaultEngine(scenario).run()
    spells = dark_spells(package)
    east = [s for s in spells if s[0] == "new_orleans_east"]
    assert east and east[0][2] - east[0][1] >= 72  # hours on this clock
