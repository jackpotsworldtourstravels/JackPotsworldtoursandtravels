"""Travel Tips — destination guidance (Demo Enhancement Pack, Feature 5).

Creates ``hotel_travel_tips`` (one row per destination city) and seeds it for the
cities the catalogue covers. STRUCTURED DEMO CONTENT, written to avoid unverified
factual claims: general orientation, seasonal advice phrased as guidance, the
kinds of transport available, a few well-known places by name, and practical
pointers. No statistics, prices or opening hours are stated as fact; the UI marks
it demo and tells the reader to verify before travelling.

DEPENDS ON 0124 (down_revision). DOWNGRADE drops the table.
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = "0125_travel_tips"
down_revision: Union[str, None] = "0124_curated_demo_hotels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hotel_travel_tips",
        sa.Column("tip_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("city", sa.String(length=80), nullable=False),
        sa.Column("overview", sa.Text(), nullable=False),
        sa.Column("best_time", sa.Text(), nullable=False),
        sa.Column("getting_around", sa.Text(), nullable=False),
        sa.Column("nearby_attractions", sa.ARRAY(sa.String(length=120)), nullable=False,
                  server_default="{}"),
        sa.Column("practical", sa.ARRAY(sa.String(length=200)), nullable=False,
                  server_default="{}"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("city", name="uq_hotel_travel_tips_city"),
    )

    tips = sa.table(
        "hotel_travel_tips",
        sa.column("city", sa.String),
        sa.column("overview", sa.Text),
        sa.column("best_time", sa.Text),
        sa.column("getting_around", sa.Text),
        sa.column("nearby_attractions", sa.ARRAY(sa.String)),
        sa.column("practical", sa.ARRAY(sa.String)),
    )

    def row(city, overview, best_time, getting_around, attractions, practical):
        return dict(city=city, overview=overview, best_time=best_time,
                    getting_around=getting_around, nearby_attractions=attractions,
                    practical=practical)

    COMMON_PRACTICAL = [
        "Currency is the Indian Rupee (INR); cards are widely accepted and ATMs are easy to find.",
        "Ride-hailing apps and prepaid taxis are a simple way to get around.",
        "Carry a government photo ID — hotels ask for one at check-in.",
        "Tap water is best avoided; bottled or filtered water is the norm.",
    ]

    op.bulk_insert(tips, [
        row("Hyderabad",
            "A large southern city known for its old quarter, lakeside promenades and a famous food scene.",
            "The cooler, drier months (roughly October to March) are the most comfortable for sightseeing; summers can be hot.",
            "Ride-hailing and auto-rickshaws cover the city; a metro serves several of the busier corridors.",
            ["Charminar", "Golconda Fort", "Hussain Sagar Lake", "Ramoji Film City"],
            COMMON_PRACTICAL + ["The old city is famous for biryani and haleem — go hungry."]),
        row("Bengaluru",
            "A green, high-altitude tech hub with parks, lakes and a lively cafe and craft-beer culture.",
            "Pleasant for much of the year thanks to the elevation; the monsoon months see regular showers.",
            "Ride-hailing is the easiest option; a growing metro links many central areas.",
            ["Lalbagh Botanical Garden", "Cubbon Park", "Bangalore Palace", "Vidhana Soudha"],
            COMMON_PRACTICAL + ["Traffic builds at peak hours — allow extra time between stops."]),
        row("Goa",
            "India's beach state, pairing a long coastline with relaxed towns and a Portuguese-influenced old quarter.",
            "The dry season (roughly November to February) is the classic window; the monsoon is green but wet.",
            "Hired scooters and taxis are the usual way to hop between beaches; distances are short.",
            ["Calangute & Baga beaches", "Fort Aguada", "Basilica of Bom Jesus", "Dudhsagar Falls"],
            COMMON_PRACTICAL + ["Respect beach-safety flags and local swimming advice."]),
        row("Udaipur",
            "A lakeside city in Rajasthan known for its palaces, narrow old-town lanes and sunset views.",
            "The cooler months (roughly October to March) suit walking the old town; summers are hot.",
            "Auto-rickshaws and ride-hailing cover the compact centre; many sights are walkable.",
            ["Lake Pichola", "City Palace", "Jag Mandir", "Fateh Sagar Lake"],
            COMMON_PRACTICAL + ["Dress modestly when visiting temples and palace interiors."]),
        row("Munnar",
            "A hill town in Kerala set among rolling tea gardens, cool air and misty viewpoints.",
            "Clear, cool weather is most likely outside the heavy-monsoon months; mornings can be chilly.",
            "A hired car or taxi is the practical way to reach the estates and viewpoints along winding roads.",
            ["Tea gardens & estate walks", "Eravikulam National Park", "Mattupetty Dam", "Top Station viewpoint"],
            COMMON_PRACTICAL + ["Roads are winding — allow time and pack a light layer for the evenings."]),
        row("Jaipur",
            "Rajasthan's 'Pink City', with hilltop forts, bazaars and grand palace architecture.",
            "The cooler months (roughly October to March) are the most comfortable; summers are very hot.",
            "Ride-hailing and auto-rickshaws are easy; the old city is best explored on foot in parts.",
            ["Amber Fort", "Hawa Mahal", "City Palace", "Jantar Mantar"],
            COMMON_PRACTICAL + ["Bargaining is normal in the bazaars — do it good-naturedly."]),
        row("Pune",
            "A university and tech city near the Western Ghats, with hill forts and an easy weekend pace.",
            "Comfortable for much of the year; the monsoon brings lush greenery and regular rain.",
            "Ride-hailing covers the city; nearby hills are best reached by car.",
            ["Shaniwar Wada", "Aga Khan Palace", "Sinhagad Fort", "Pataleshwar Caves"],
            COMMON_PRACTICAL + ["The surrounding ghats are a popular short escape in the greener months."]),
        row("Lonavala",
            "A hill station between Mumbai and Pune, popular for green valleys, lakes and viewpoints.",
            "Greenest and most dramatic during and just after the monsoon; pleasant in the cooler months too.",
            "A car is the easiest way around the viewpoints; the town itself is walkable.",
            ["Tiger's Leap viewpoint", "Bhushi Dam", "Lonavala Lake", "Karla Caves"],
            COMMON_PRACTICAL + ["Viewpoints get busy on weekends — early mornings are quieter."]),
    ])


def downgrade() -> None:
    op.drop_table("hotel_travel_tips")
