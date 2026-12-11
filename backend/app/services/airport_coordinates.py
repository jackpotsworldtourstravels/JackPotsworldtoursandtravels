"""Verified coordinates for the airports this business SELLS — the one fact the
H3 "distance from the airport" line is allowed to be built on.

WHY A SECOND AIRPORT MODULE, AND WHY ONLY COORDINATES
-----------------------------------------------------
``airport_reference.py`` already parses ``frontend/assets/js/airports.js`` for the
airports' *cities, countries and aliases* — it resolves "Goa" to GOI. It carries no
coordinates, because resolving a name to a code never needed them. H3 does: a hotel
map wants to show "12 km from Hyderabad airport", and that is a geographic fact, not
a name lookup. Rather than bolt lat/lng onto the text-only reference (and re-run its
regex over a JS file for a different purpose), the coordinates live here, keyed by
the SAME IATA codes, so the two cannot describe different airports.

These are published airport reference points (ARP), real and verifiable, NOT guesses
derived from a city name. An airport whose coordinate we are not confident about is
simply absent from this table: the nearest-airport search below then does not
consider it, and a hotel near only-absent airports reports no distance at all. That
is the honest failure the H3 brief asks for — "do not fabricate distances" — a blank,
never a plausible-looking wrong number.

Only airports the business actually sells (``airports.js``) are listed; there is no
value in a worldwide airport database this product has no booking path to.
"""
from __future__ import annotations

from typing import Optional

from app.services.geo_distance import haversine_km

#: IATA code -> (city label, latitude, longitude). Published ARP coordinates.
#: Kept to the airports airports.js sells from; extend only with a verified point.
_AIRPORTS: dict[str, tuple[str, float, float]] = {
    "HYD": ("Hyderabad", 17.2403, 78.4294),       # Rajiv Gandhi Intl (Shamshabad)
    "BLR": ("Bengaluru", 13.1979, 77.7063),       # Kempegowda Intl (Devanahalli)
    "DEL": ("Delhi", 28.5562, 77.1000),           # Indira Gandhi Intl
    "JAI": ("Jaipur", 26.8242, 75.8122),          # Jaipur Intl
    "CJB": ("Coimbatore", 11.0300, 77.0434),      # Coimbatore Intl
    "CCU": ("Kolkata", 22.6547, 88.4467),         # Netaji Subhas Chandra Bose Intl
    "NAG": ("Nagpur", 21.0922, 79.0472),          # Dr. Babasaheb Ambedkar Intl
    "TIR": ("Tirupati", 13.6325, 79.5433),        # Tirupati
    "TRV": ("Thiruvananthapuram", 8.4821, 76.9200),  # Thiruvananthapuram Intl
    "VGA": ("Vijayawada", 16.5304, 80.7968),      # Vijayawada (Gannavaram)
    "STV": ("Surat", 21.1141, 72.7418),           # Surat
    "CMB": ("Colombo", 7.1808, 79.8841),          # Bandaranaike Intl
    "JED": ("Jeddah", 21.6796, 39.1565),          # King Abdulaziz Intl
    "MED": ("Madinah", 24.5534, 39.7051),         # Prince Mohammad bin Abdulaziz
    "BAH": ("Bahrain", 26.2708, 50.6336),         # Bahrain Intl
    "BKK": ("Bangkok", 13.6900, 100.7501),        # Suvarnabhumi
}


def nearest_airport(latitude: Optional[float], longitude: Optional[float],
                    max_km: float = 150.0) -> Optional[dict]:
    """The closest sold airport to a point, as ``{code, city, distanceKm}``.

    ``None`` when the point has no coordinates (the hotel is simply not mappable),
    or when the nearest known airport is further than ``max_km`` — beyond which
    "distance from the airport" stops being a useful thing to show a traveller and
    starts being trivia. The default 150 km comfortably covers a metro and its
    airport while excluding "your Hyderabad hotel is 1,500 km from Delhi".
    """
    if latitude is None or longitude is None:
        return None
    lat, lng = float(latitude), float(longitude)
    best: Optional[tuple[str, str, float]] = None
    for code, (city, alat, alng) in _AIRPORTS.items():
        d = haversine_km(lat, lng, alat, alng)
        if best is None or d < best[2]:
            best = (code, city, d)
    if best is None or best[2] > max_km:
        return None
    return {"code": best[0], "city": best[1], "distanceKm": round(best[2], 1)}
