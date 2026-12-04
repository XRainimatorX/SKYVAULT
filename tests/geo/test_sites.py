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
