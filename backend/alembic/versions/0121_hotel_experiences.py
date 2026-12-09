"""Activities & Experiences (Demo Enhancement Pack, Feature 1).

Creates ``hotel_experiences`` and seeds clearly-marked DEMO destination content
for the cities the sample catalogue actually has (Hyderabad, Bengaluru — the
cities migration 0120 wrote onto the six seeded properties).

WHAT THIS IS, AND WHAT IT IS CAREFUL NOT TO CLAIM
-------------------------------------------------
These are editorial "things to do near this stay" records, destination-level
(keyed by ``city``), shown on the hotel Details page. Every row is ``is_demo =
true`` and carries only an ``indicative_price_inr`` — a demo guide price that is
never a quote, never charged, and never read by the booking/quote/refund maths.
No row claims to be bookable supplier inventory, and no ``image_key`` is a
photograph of a real place (the UI renders a category illustration).

The attractions named are real, public landmarks (Charminar, Golconda, Lalbagh,
Nandi Hills); the *tours* around them are demo products. Durations and prices are
labelled indicative and demo in the API and UI.

DOWNGRADE drops the table (and with it only this feature's demo rows).
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0121_hotel_experiences"
down_revision: Union[str, None] = "0120_hotel_seed_coordinates"
branch_labels = None
depends_on = None


# (city, category, name, duration, location, price, image_key, [highlights], sort, description)
_SEED = [
    # -- Hyderabad --------------------------------------------------------
    ("Hyderabad", "sightseeing", "Charminar & Old City Heritage Walk",
     "3 hours", "Charminar, Old City", 899, "exp-sightseeing",
     ["Charminar up close", "Laad Bazaar bangles", "Mecca Masjid courtyard"], 1,
     "A guided morning walk through the 16th-century heart of Hyderabad, ending at the bustling Laad Bazaar."),
    ("Hyderabad", "attraction", "Golconda Fort Sound & Light Show",
     "2 hours", "Golconda Fort", 650, "exp-attraction",
     ["Hilltop fort ruins", "Acoustic marvels", "Evening light show"], 2,
     "Explore the acoustics and ramparts of Golconda, then settle in for the narrated sound-and-light show."),
    ("Hyderabad", "city", "Hyderabadi Biryani Food Trail",
     "4 hours", "Old City food streets", 1499, "exp-city",
     ["Dum biryani tasting", "Irani chai & Osmania", "Haleem in season"], 3,
     "A tasting trail across the city's legendary biryani houses, Irani cafes and street-food lanes."),
    ("Hyderabad", "adventure", "Rappelling & Zip-line at Moula Ali",
     "Half day", "Moula Ali Hills", 1799, "exp-adventure",
     ["Guided rappelling", "Zip-line run", "Safety gear provided"], 4,
     "Beginner-friendly rock rappelling and a zip-line run on the granite hills, with certified guides."),
    ("Hyderabad", "spa", "Ayurvedic Spa & Wellness Afternoon",
     "2 hours", "City wellness centre", 2499, "exp-spa",
     ["Abhyanga massage", "Steam & relaxation", "Herbal tea"], 5,
     "An unwinding Ayurvedic massage and steam session at a partner wellness centre."),
    ("Hyderabad", "attraction", "Ramoji Film City Day Tour",
     "Full day", "Ramoji Film City", 1250, "exp-attraction",
     ["Studio sets & shows", "Guided buggy tour", "Lunch included"], 6,
     "A full day at the world's largest film-studio complex, with sets, live shows and a guided tour."),
    ("Hyderabad", "family", "Nehru Zoological Park Family Safari",
     "Half day", "Bahadurpura", 499, "exp-family",
     ["Lion safari ride", "Butterfly park", "Kid-friendly trails"], 7,
     "A relaxed family outing with a safari ride, butterfly park and easy walking trails."),

    # -- Bengaluru --------------------------------------------------------
    ("Bengaluru", "sightseeing", "Bangalore Palace & Cubbon Park Walk",
     "3 hours", "Central Bengaluru", 799, "exp-sightseeing",
     ["Tudor-style palace", "Cubbon Park greenery", "Vidhana Soudha views"], 1,
     "A guided stroll through the Bangalore Palace grounds and the green heart of the city."),
    ("Bengaluru", "city", "Craft Brewery & Food Tour",
     "Evening", "Indiranagar", 1899, "exp-city",
     ["Microbrewery tastings", "Local plates", "Live-music pubs"], 2,
     "An evening sampling Bengaluru's microbrewery scene and the plates that go with it."),
    ("Bengaluru", "adventure", "Nandi Hills Sunrise Cycling",
     "Half day", "Nandi Hills", 1299, "exp-adventure",
     ["Pre-dawn ride", "Hilltop sunrise", "Cycle & gear included"], 3,
     "A pre-dawn cycle up to Nandi Hills for the sunrise, with bikes and support provided."),
    ("Bengaluru", "spa", "Wellness & Yoga Retreat Session",
     "2 hours", "City studio", 1999, "exp-spa",
     ["Guided yoga", "Breathwork", "Relaxation massage"], 4,
     "A restorative yoga and relaxation session at a partner city studio."),
    ("Bengaluru", "attraction", "Lalbagh Botanical Garden Guided Tour",
     "2 hours", "Lalbagh", 399, "exp-attraction",
     ["Glass House", "Century-old trees", "Lake walk"], 5,
     "A naturalist-led walk through Lalbagh's historic Glass House, rockscape and lake."),
    ("Bengaluru", "family", "Wonderla Amusement Park Day",
     "Full day", "Mysore Road", 1599, "exp-family",
     ["Rides for all ages", "Wave pool", "Family packages"], 6,
     "A full day of rides and a wave pool at the city's favourite amusement park."),
]


def upgrade() -> None:
    op.create_table(
        "hotel_experiences",
        sa.Column("experience_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("city", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("duration", sa.String(length=60), nullable=True),
        sa.Column("location", sa.String(length=150), nullable=True),
        sa.Column("indicative_price_inr", sa.Numeric(10, 2), nullable=True),
        sa.Column("image_key", sa.String(length=60), nullable=True),
        sa.Column("highlights", postgresql.ARRAY(sa.String(length=160)),
                  nullable=False, server_default="{}"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "category IN ('sightseeing','city','adventure','spa','attraction','family')",
            name="ck_hotel_experiences_category",
        ),
        sa.CheckConstraint(
            "indicative_price_inr IS NULL OR indicative_price_inr >= 0",
            name="ck_hotel_experiences_price_nonneg",
        ),
    )
    op.create_index("ix_hotel_experiences_city_active", "hotel_experiences", ["city", "is_active"])

    rows = [
        {
            "city": city, "category": cat, "name": name, "description": desc,
            "duration": duration, "location": loc, "indicative_price_inr": price,
            "image_key": img, "highlights": highlights, "is_demo": True,
            "is_active": True, "sort_order": sort,
        }
        for (city, cat, name, duration, loc, price, img, highlights, sort, desc) in _SEED
    ]
    op.bulk_insert(
        sa.table(
            "hotel_experiences",
            sa.column("city", sa.String),
            sa.column("category", sa.String),
            sa.column("name", sa.String),
            sa.column("description", sa.Text),
            sa.column("duration", sa.String),
            sa.column("location", sa.String),
            sa.column("indicative_price_inr", sa.Numeric),
            sa.column("image_key", sa.String),
            sa.column("highlights", postgresql.ARRAY(sa.String)),
            sa.column("is_demo", sa.Boolean),
            sa.column("is_active", sa.Boolean),
            sa.column("sort_order", sa.SmallInteger),
        ),
        rows,
    )


def downgrade() -> None:
    op.drop_index("ix_hotel_experiences_city_active", table_name="hotel_experiences")
    op.drop_table("hotel_experiences")
