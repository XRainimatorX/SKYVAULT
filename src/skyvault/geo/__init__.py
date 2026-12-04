"""Real space = OpenStreetMap features and terrain elevation made a world's space.

Important:
Formal Spec section 20 C: GIS data, network graphs, spatial indexing.
Every function here is pure: it takes what a GIS source returned (an
Overpass JSON answer, a Terrarium elevation tile already decoded to RGB
rows) and returns plain data. Fetching is done by scripts/data/, so a world
built from real data reproduces without the network.

osm         Overpass JSON -> points, lines and areas with their tags
elevation   Terrarium tiles -> metres; tile maths; a minimal PNG decoder
grid        features + elevation -> rows of terrain symbols for a grid world
network     places, roads and facilities -> a district_network space_model
reference   the geo_reference block a space_model carries (where it is on Earth)
"""

from .elevation import decode_png, decode_terrarium, sample_elevation, tile_of
from .grid import GridFrame, terrain_rows
from .network import district_network
from .osm import features
from .reference import geo_reference, haversine_m

__all__ = [
    "GridFrame",
    "decode_png",
    "decode_terrarium",
    "district_network",
    "features",
    "geo_reference",
    "haversine_m",
    "sample_elevation",
    "terrain_rows",
    "tile_of",
]
