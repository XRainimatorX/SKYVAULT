[out:json][timeout:60];
(
  node["place"~"suburb|neighbourhood|quarter"](29.90,-90.14,30.07,-89.92);
  nwr["power"="substation"](29.90,-90.14,30.07,-89.92);
  nwr["amenity"="hospital"](29.90,-90.14,30.07,-89.92);
);
out center;
