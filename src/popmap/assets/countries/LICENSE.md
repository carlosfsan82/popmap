# Natural Earth admin-0 countries, 1:50m

`ne_50m_admin_0_countries.gpkg` is the Natural Earth 1:50m Admin 0 – Countries layer, version 5.1.1,
from https://www.naturalearthdata.com/downloads/50m-cultural-vectors/

Natural Earth is in the public domain: "All versions of Natural Earth raster + vector map data
found on this website are in the public domain."
(https://www.naturalearthdata.com/about/terms-of-use/)

Changes from the original: converted from shapefile to GeoPackage (EPSG:4326), and only the
fields `ADMIN`, `NAME`, `NAME_LONG`, `FORMAL_EN`, `NAME_EN`, `ISO_A2_EH`, `ISO_A3_EH`,
`ADM0_A3` and the geometry are kept.

popmap uses this layer only to look up countries by code or name and to find which countries a
shape touches. It is too coarse to clip or frame a map.
