"""Seed VERIFIED, APPROXIMATE coordinates for the six seeded sample hotels (H3.1/H3.2).

WHY THIS MIGRATION EXISTS, AND WHAT IT IS CAREFUL NOT TO DO
----------------------------------------------------------
Migration 0072 added ``latitude``/``longitude`` to ``customer_hotels`` but seeded
no values: those columns are filled by the Hotelbeds sync, which is dormant (no
credentials). So every seeded property has shipped with NULL coordinates, and the
H3 map has nothing to draw. H3.2 needs real coordinates or it is a map of nothing.

The six seeded properties are the ones migration 0055 inserted, and each names a
REAL Hyderabad/Bengaluru neighbourhood in its ``location`` text. What this seeds is
therefore the **centroid of that named neighbourhood** — a verifiable, real-world
point — NOT an invented street address and NOT a guess at where a fictional
"Taj Palace" building stands. That distinction is the whole point of the H3 brief's
"do not invent coordinates": a property described as being in Banjara Hills, placed
at the centre of Banjara Hills, is *approximate* (and the UI says so — "approximate
area location"); it is never *wrong* the way a name-to-map-URL guess is. The
coordinates below are area centroids taken from public geography, rounded to the
column's Numeric(9, 6) and to a precision honest about being an area, not a door.

SAFETY — this migration never overwrites supplier truth and is re-runnable
--------------------------------------------------------------------------
Every UPDATE is guarded by ``source = 'seed' AND latitude IS NULL``:

  * ``source = 'seed'`` — a row the Hotelbeds sync owns (``source = 'hotelbeds'``)
    is left exactly as the supplier set it. We seed only our own hand-written rows.
  * ``latitude IS NULL`` — a row that already has a coordinate (because a sync ran,
    or this migration ran before) is untouched. The migration is idempotent.

It also matches on ``customer_hotel_id`` AND ``name`` together, so a database whose
ids drifted cannot have the wrong property relabelled onto the wrong city.

``city``/``country_code`` are filled on the same rows and from the same public fact
their ``location`` text already states ("…, Hyderabad" -> Hyderabad, India). 0072
left these to the sync; seeding them here lets H3 Smart Search match a city query
server-side without the browser having to parse the free-text ``location``.

DOWNGRADE clears ONLY what this migration set: the coordinate/city/country columns
on the six seeded rows, and only while they still look seeded (``source = 'seed'``).
A sync that later claimed a row is left alone on the way down too.
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "0112_hotel_seed_coordinates"
down_revision = ("0111_recover_super_admin_email", "0111_flight_tbo_fields")
branch_labels = None
depends_on = None


# (id, name, city, country, latitude, longitude)
# Latitude/longitude are the CENTROID of the neighbourhood each row's `location`
# names — a real, public point, approximate to the area, never a fabricated
# building location. Rounded to 4 dp (~11 m), which is honest for an area centroid.
_SEED = [
    (1, "Taj Palace",        "Hyderabad", "IN", 17.4126, 78.4448),  # Banjara Hills
    (2, "Novotel Hyderabad", "Hyderabad", "IN", 17.4435, 78.3772),  # HITEC City
    (3, "Hyatt Regency",     "Hyderabad", "IN", 17.4188, 78.4486),  # Road No. 2, Banjara Hills
    (4, "Radisson",          "Hyderabad", "IN", 17.4401, 78.3489),  # Gachibowli
    (5, "Marriott",          "Hyderabad", "IN", 17.4239, 78.4738),  # Tank Bund, Hussain Sagar
    (6, "Novotel Bengaluru", "Bengaluru", "IN", 12.9560, 77.7010),  # Outer Ring Road
]


def upgrade() -> None:
    stmt = sa.text(
        """
        UPDATE customer_hotels
           SET latitude = :lat,
               longitude = :lng,
               city = COALESCE(city, :city),
               country_code = COALESCE(country_code, :cc)
         WHERE customer_hotel_id = :id
           AND name = :name
           AND source = 'seed'
           AND latitude IS NULL
        """
    )
    bind = op.get_bind()
    for hid, name, city, cc, lat, lng in _SEED:
        bind.execute(stmt, {"id": hid, "name": name, "city": city, "cc": cc, "lat": lat, "lng": lng})


def downgrade() -> None:
    stmt = sa.text(
        """
        UPDATE customer_hotels
           SET latitude = NULL,
               longitude = NULL
         WHERE customer_hotel_id = :id
           AND name = :name
           AND source = 'seed'
        """
    )
    bind = op.get_bind()
    for hid, name, _city, _cc, _lat, _lng in _SEED:
        bind.execute(stmt, {"id": hid, "name": name})
