"""Terrain elevation from Terrarium tiles (AWS Terrain Tiles, Mapzen encoding).

Important:
A Terrarium tile is a 256 x 256 PNG whose pixel encodes metres as
(R * 256 + G + B / 256) - 32768, on the Web Mercator tile grid. decode_png
reads the 8-bit RGB / RGBA, non-interlaced PNGs these tiles are, so no
imaging library is needed.
"""

import math
import struct
import zlib
from typing import Any

TILE = 256


def tile_of(lat: float, lon: float, zoom: int) -> tuple[int, int, float, float]:
    """(x, y, px, py): the Web Mercator tile holding a point and the pixel inside it."""
    n = 2**zoom
    fx = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(lat)
    fy = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n
    x, y = int(fx), int(fy)
    return x, y, (fx - x) * TILE, (fy - y) * TILE


def decode_terrarium(rgb_rows: list[list[tuple[int, int, int]]]) -> list[list[float]]:
    """Metres for every pixel of a Terrarium tile given as rows of (R, G, B)."""
    return [[r * 256 + g + b / 256 - 32768 for r, g, b in row] for row in rgb_rows]


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def decode_png(data: bytes) -> list[list[tuple[int, int, int]]]:
    """
    Rows of (R, G, B) of an 8-bit RGB or RGBA non-interlaced PNG. Raises
    ValueError for anything else rather than guessing.
    """
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    position, idat, header = 8, b"", None
    while position < len(data):
        (length,) = struct.unpack(">I", data[position : position + 4])
        kind = data[position + 4 : position + 8]
        body = data[position + 8 : position + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
        position += 12 + length
    if header is None:
        raise ValueError("PNG without IHDR")
    width, height, depth, colour, _, _, interlace = header
    if depth != 8 or colour not in (2, 6) or interlace != 0:
        raise ValueError("only 8-bit RGB / RGBA non-interlaced PNGs are read")
    channels = 3 if colour == 2 else 4
    stride = width * channels
    raw = zlib.decompress(idat)
    rows: list[list[tuple[int, int, int]]] = []
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, line = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + left) & 0xFF
            elif kind == 2:
                line[i] = (line[i] + up) & 0xFF
            elif kind == 3:
                line[i] = (line[i] + (left + up) // 2) & 0xFF
            elif kind == 4:
                line[i] = (line[i] + _paeth(left, up, corner)) & 0xFF
            elif kind != 0:
                raise ValueError(f"unknown PNG filter {kind}")
        rows.append(
            [tuple(line[i : i + 3]) for i in range(0, stride, channels)]  # type: ignore[misc]
        )
        previous = line
    return rows


def sample_elevation(
    tiles: dict[tuple[int, int], list[list[float]]],
    zoom: int,
    lat: float,
    lon: float,
) -> float:
    """Metres at a point, bilinear between the four nearest pixels of the tiles."""
    x, y, px, py = tile_of(lat, lon, zoom)
    gx, gy = x * TILE + px - 0.5, y * TILE + py - 0.5
    x0, y0 = math.floor(gx), math.floor(gy)
    fx, fy = gx - x0, gy - y0

    def at(ax: int, ay: int) -> float:
        tile = tiles[(ax // TILE, ay // TILE)]
        return tile[ay % TILE][ax % TILE]

    top = at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx
    bottom = at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx
    return top * (1 - fy) + bottom * fy


def tiles_for(bbox: list[float], zoom: int) -> list[tuple[int, int]]:
    """Every tile (x, y) a [south, west, north, east] box touches, plus a margin."""
    south, west, north, east = bbox
    x0, y0, _, _ = tile_of(north, west, zoom)
    x1, y1, _, _ = tile_of(south, east, zoom)
    return [(x, y) for x in range(x0 - 1, x1 + 2) for y in range(y0 - 1, y1 + 2)]


def describe(tiles: dict[tuple[int, int], Any], zoom: int) -> dict[str, Any]:
    return {"zoom": zoom, "tiles": sorted([list(key) for key in tiles])}
