[out:json][timeout:90];
(
  way["building"](39.80599,-77.23636,39.81680,-77.21531);
  way["highway"](39.80599,-77.23636,39.81680,-77.21531);
  way["landuse"~"forest|reservoir"](39.80599,-77.23636,39.81680,-77.21531);
  way["natural"~"wood|water"](39.80599,-77.23636,39.81680,-77.21531);
  relation["natural"~"wood|water"](39.80599,-77.23636,39.81680,-77.21531);
  way["leisure"="park"](39.80599,-77.23636,39.81680,-77.21531);
  way["waterway"~"river|canal|stream"](39.80599,-77.23636,39.81680,-77.21531);
);
out geom;
