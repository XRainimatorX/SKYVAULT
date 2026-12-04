"""Phase 24: GIS input turned into a world's space, on inputs worked by hand."""

import struct
import zlib

import pytest

from skyvault.geo import (
    GridFrame,
    decode_png,
    decode_terrarium,
    district_network,
    features,
    geo_reference,
    haversine_m,
    sample_elevation,
    terrain_rows,
    tile_of,
)
from skyvault.geo.grid import GRID_CLASSES
from skyvault.geo.osm import classified
from skyvault.geo.site import MILITARY_SYMBOLS

# a 0.004 x 0.004 degree box cut into 4 x 4 cells
BOX = (40.0, -77.0, 40.004, -76.996)
FRAME = GridFrame(BOX, 4, 4)


def square(x0, y0, x1, y1):
    """A closed ring over cells x0..x1, y0..y1 (cell coordinates, exclusive end)."""
    (n, w), (s, e) = FRAME.point(x0, y0), FRAME.point(x1, y1)
    return [[n, w], [n, e], [s, e], [s, w], [n, w]]


def test_overpass_elements_become_points_lines_and_areas():
    def geometry(ring):
        return [{"lat": a, "lon": b} for a, b in ring]

    road = [[40.0, -77.0], [40.004, -76.996]]
    answer = {
        "elements": [
            {"type": "node", "id": 1, "lat": 40.001, "lon": -76.999,
             "tags": {"place": "suburb"}},
            {"type": "way", "id": 2, "tags": {"highway": "primary"},
             "geometry": geometry(road)},
            {"type": "way", "id": 3, "tags": {"building": "yes"},
             "geometry": geometry(square(0, 0, 1, 1))},
            {"type": "way", "id": 4, "tags": {"highway": "pedestrian"},
             "geometry": geometry(square(0, 0, 1, 1))},
            {"type": "way", "id": 5, "tags": {"power": "substation"},
             "center": {"lat": 40.002, "lon": -76.998}},
            {"type": "relation", "id": 6,
             "tags": {"type": "multipolygon", "natural": "wood"},
             "members": [
                 {"role": "outer", "geometry": geometry(square(2, 2, 4, 4))},
                 {"role": "inner", "geometry": geometry(square(3, 3, 4, 4))},
             ]},
            {"type": "way", "id": 7, "tags": {"building": "yes"}},
        ]
    }  # fmt: skip
    found = {f["osm"]: f["kind"] for f in features(answer)}
    assert found == {
        "node/1": "point",
        "way/2": "line",
        "way/3": "area",
        "way/4": "line",  # a closed highway is a line, not an area
        "way/5": "point",
        "relation/6#0": "area",
    }


def area(osm, tags, ring):
    return {"osm": osm, "kind": "area", "tags": tags, "coords": ring}


def line(osm, tags, coords):
    return {"osm": osm, "kind": "line", "tags": tags, "coords": coords}


def test_a_cell_takes_the_area_holding_most_of_it():
    # the building covers cell (0, 0) whole and a third of cell (1, 0)
    building = area("way/1", {"building": "yes"}, square(0, 0, 1.34, 1))
    wood = area("way/2", {"landuse": "forest"}, square(2, 2, 4, 4))
    lake = area("way/3", {"natural": "water"}, square(3, 0, 4, 1))
    rows = terrain_rows([building, wood, lake], FRAME, MILITARY_SYMBOLS)
    assert rows == ["B..w", "....", "..ff", "..ff"]


def test_roads_mark_their_cells_and_cross_rivers_on_bridges():
    middle = FRAME.point(0, 1.5)[0]
    road = line(
        "way/1", {"highway": "residential"}, [[middle, BOX[1]], [middle, BOX[3]]]
    )
    path = line(
        "way/2", {"highway": "footway"}, [[BOX[0], -76.9985], [BOX[2], -76.9985]]
    )
    x = FRAME.point(2.5, 0)[1]
    river = line("way/3", {"waterway": "river"}, [[BOX[2], x], [BOX[0], x]])
    rows = terrain_rows([road, path, river], FRAME, MILITARY_SYMBOLS)
    assert rows == ["..w.", "rr=r", "..w.", "..w."]


def test_steep_open_ground_becomes_hill_and_rock():
    size = FRAME.cell_size_m()
    flat = [[100.0] * 4 for _ in range(4)]
    flat[0][3] = 100 + 0.1 * size  # 10 % rise to its neighbours: hill
    flat[3][0] = 100 + 0.5 * size  # 50 %: rock
    rows = terrain_rows([], FRAME, MILITARY_SYMBOLS, flat)
    # the neighbours of a steep cell are steep too
    assert rows == ["..hh", "...h", "^...", "^^.."]
    gentle = [[100.0 + 0.05 * size * x for x in range(4)] for _ in range(4)]
    assert terrain_rows([], FRAME, MILITARY_SYMBOLS, gentle) == ["...."] * 4


def test_reduced_features_build_the_same_grid():
    building = area("way/1", {"building": "yes", "name": "x"}, square(0, 0, 2, 2))
    road = line("way/2", {"highway": "primary"}, [[40.0035, -77.0], [40.0035, -76.996]])
    track = line("way/3", {"highway": "track"}, [[40.0005, -77.0], [40.0005, -76.996]])
    reduced = classified([building, road, track], GRID_CLASSES)
    assert [f["class"] for f in reduced] == ["building", "road"]
    assert "tags" not in reduced[0]
    assert terrain_rows(reduced, FRAME, MILITARY_SYMBOLS) == terrain_rows(
        [building, road, track], FRAME, MILITARY_SYMBOLS
    )


def png(rows):
    """An 8-bit RGB PNG with filter 1 (sub) on every row."""
    raw = b""
    for row in rows:
        line_bytes, previous = bytearray([1]), (0, 0, 0)
        for pixel in row:
            line_bytes += bytes(
                (c - p) & 0xFF for c, p in zip(pixel, previous, strict=True)
            )
            previous = pixel
        raw += bytes(line_bytes)

    def chunk(kind, body):
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_terrarium_pixels_decode_to_metres():
    # 128 * 256 + 0 + 0 - 32768 = 0 m; (128, 100, 128) = 100.5 m; (127, 255, 0) = -1 m
    pixels = [[(128, 0, 0), (128, 100, 128)], [(127, 255, 0), (130, 0, 0)]]
    assert decode_png(png(pixels)) == pixels
    assert decode_terrarium(pixels) == [[0.0, 100.5], [-1.0, 512.0]]
    with pytest.raises(ValueError, match="not a PNG"):
        decode_png(b"GIF89a")


def test_tiles_and_sampling():
    # zoom 0: the whole world is one tile; Greenwich on the equator is its centre
    assert tile_of(0.0, 0.0, 0) == (0, 0, 128.0, 128.0)
    x, y, _, _ = tile_of(39.81, -77.23, 14)
    assert (x, y) == (4677, 6213)
    ramp = [[float(px) for px in range(256)] for _ in range(256)]
    lat, lon = 0.0, -180 + 360 * (100.5 / 256)  # the centre of pixel 100
    assert sample_elevation({(0, 0): ramp}, 0, lat, lon) == pytest.approx(100.0)


def test_a_district_network_from_places_and_roads():
    places = {"a": (40.0, -77.0), "b": (40.0, -76.99), "c": (40.01, -76.99)}
    roads = [[[40.0, -77.0], [40.0, -76.99]], [[40.0, -76.99], [40.01, -76.99]]]
    built = district_network(places, roads, {"sub_1": ("substation", (40.0, -76.992))})
    space = built["space_model"]
    assert space["nodes"] == ["a", "b", "c", "sub_1"]
    ab = haversine_m(40.0, -77.0, 40.0, -76.99) / 1000 * 1.3
    assert space["edges"][:2] == [
        ["a", "b", round(ab, 2)],
        ["b", "c", pytest.approx(1.45, abs=0.01)],
    ]
    assert ["a", "c"] not in [
        e[:2] for e in space["edges"]
    ]  # no road joins them directly
    assert built["district_of"] == {"sub_1": "b"}
    assert space["node_units"]["sub_1"] == "substation"
    assert space["units"] == ["district", "substation"]
    with pytest.raises(ValueError):
        district_network({"a": (0.0, 0.0)}, [])


def test_the_geo_reference_block():
    found = geo_reference(
        [39.8, -77.24, 39.82, -77.21], [{"id": "openstreetmap"}], cell_size_m=100
    )
    assert found["crs"] == "EPSG:4326" and found["origin"] == "north_west"
    with pytest.raises(ValueError):
        geo_reference([39.82, -77.24, 39.8, -77.21], [{"id": "x"}])


def test_where_areas_overlap_water_beats_building_beats_forest():
    wood = area("way/1", {"natural": "wood"}, square(0, 0, 4, 4))
    house = area("way/2", {"building": "yes"}, square(1, 1, 2, 2))
    pond = area("way/3", {"natural": "water"}, square(2, 2, 3, 3))
    rows = terrain_rows([wood, house, pond], FRAME, MILITARY_SYMBOLS)
    assert rows == ["ffff", "fBff", "ffwf", "ffff"]
