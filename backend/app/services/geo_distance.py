"""Great-circle distance, nothing else.

One pure function, no I/O, no dependencies beyond the standard library, so it can
be imported by any service and exercised by a unit test without a database. H3's
location features (hotel -> nearest airport, distance-based discovery) all reduce
to "how far apart are two lat/lng points", and that is this.

The haversine formula is used rather than a projected/planar approximation because
the points can be hundreds of kilometres apart (a Hyderabad hotel and a Bengaluru
airport) where a flat-earth shortcut is visibly wrong. Earth is modelled as a
sphere of radius 6371 km — the standard mean radius — which is accurate to a few
tenths of a percent, far finer than the coordinates themselves (area centroids,
honest to the neighbourhood, not the metre).
"""
from __future__ import annotations

import math

#: Mean Earth radius, kilometres. The usual figure; good to ~0.3%.
_EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres between two WGS84 points.

    Returns a non-negative float. Inputs are degrees. No rounding is applied here;
    callers round for display, because the honest precision depends on how the
    coordinates were obtained, which this function cannot know.
    """
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2)
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))
