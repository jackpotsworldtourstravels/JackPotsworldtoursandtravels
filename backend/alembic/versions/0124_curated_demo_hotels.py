"""Curated For You — additional DEMO catalogue hotels (Demo Enhancement Pack, Feature 4).

Feature 4 groups ACTUAL catalogue hotels into themed collections (beachfront,
luxury, family, weekend, budget, popular destinations). The six properties seeded
in 0055 are all city hotels in Hyderabad/Bengaluru, so several themes could not be
filled HONESTLY from them — and the pack's safety rule forbids false claims (a
Hyderabad city hotel is not "beachfront"). This migration seeds a handful of
additional DEMO properties that genuinely fit the themes (a Goa beachfront resort,
a hill-station weekend retreat, a family apartment, a budget inn, …), each a real
``customer_hotels`` row with coordinates and rooms, exactly like the 0055 seed.

STILL A STAND-IN. Like 0055, these are demo catalogue rows, not real supplier
inventory; coordinates are APPROXIMATE destination points (as in 0120). The
recommendation logic that sorts them into collections lives in
``customer_hotel_curated_service`` and is surfaced as DEMO in the UI.

DEPENDS ON 0123 (down_revision). DOWNGRADE deletes exactly the rows it added
(ids 7–13 and their rooms) and rewinds the identity sequence.
"""
from __future__ import annotations

from typing import Union

from alembic import op

revision: str = "0124_curated_demo_hotels"
down_revision: Union[str, None] = "0123_loyalty_rewards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO customer_hotels
            (customer_hotel_id, name, description, star_rating, guest_rating, location,
             distance_km, price_per_night, amenities, image_key, images, cancellation_policy,
             property_type, highlights, city, country_code, latitude, longitude, source)
        VALUES
            (7, 'Sea Breeze Resort', 'A beachfront resort a few steps from Calangute beach, with '
             'sea-view rooms, a large outdoor pool and a full-service spa.',
             5, 4.6, 'Calangute, Goa', 3.5, 14000,
             ARRAY['Free Wi-Fi','Beachfront','Pool','Spa','Restaurant'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 48 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Resort', ARRAY['Private beach access','Sea-view rooms','Beachfront location'],
             'Goa', 'IN', 15.544000, 73.755000, 'seed'),
            (8, 'Coral Sands Beachfront', 'A relaxed beachfront stay at Baga with family rooms, a '
             'kids pool and an all-day beach shack menu.',
             4, 4.3, 'Baga, Goa', 4.0, 8800,
             ARRAY['Free Wi-Fi','Beachfront','Pool','Family rooms','Breakfast'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 24 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Resort', ARRAY['Beachfront location','Family-friendly','Kids pool'],
             'Goa', 'IN', 15.556000, 73.751600, 'seed'),
            (9, 'The Lake Palace Udaipur', 'Lake-view suites on Lake Pichola in a heritage setting, '
             'with a spa, a pool and fine dining.',
             5, 4.7, 'Lake Pichola, Udaipur', 2.0, 16500,
             ARRAY['Free Wi-Fi','Lake view','Spa','Pool','Fine dining'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 48 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Resort', ARRAY['Lake-view suites','Luxury escape','Heritage setting'],
             'Udaipur', 'IN', 24.576000, 73.680000, 'seed'),
            (10, 'Hillcrest Retreat Munnar', 'A quiet hill retreat among the tea gardens, with '
             'mountain-view rooms, an evening bonfire and guided estate walks.',
             4, 4.4, 'Munnar, Kerala', 5.0, 6800,
             ARRAY['Free Wi-Fi','Mountain view','Bonfire','Breakfast'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 24 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Homestay', ARRAY['Weekend getaway','Hill-station views','Tea-garden walks'],
             'Munnar', 'IN', 10.088900, 77.059500, 'seed'),
            (11, 'FamilyStay Suites Jaipur', 'Spacious family apartments with connecting rooms, a '
             'kids play area and a small outdoor pool.',
             4, 4.2, 'Malviya Nagar, Jaipur', 6.0, 5200,
             ARRAY['Free Wi-Fi','Kids play area','Family rooms','Pool','Breakfast'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 24 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Apartment', ARRAY['Family-friendly','Connecting rooms','Kids play area'],
             'Jaipur', 'IN', 26.854000, 75.813000, 'seed'),
            (12, 'Budget Inn Express Pune', 'A clean, no-frills budget stay near the Hinjawadi IT '
             'park, with free Wi-Fi and a simple breakfast.',
             3, 3.9, 'Hinjawadi, Pune', 8.0, 2400,
             ARRAY['Free Wi-Fi','Breakfast'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 24 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Hotel', ARRAY['Budget-friendly','Great value','Near IT park'],
             'Pune', 'IN', 18.591200, 73.738900, 'seed'),
            (13, 'Lakeside Weekend Villas', 'Private lakeside villas in Lonavala for a weekend away, '
             'each with a plunge pool and a family layout.',
             4, 4.3, 'Lonavala, Maharashtra', 4.5, 7200,
             ARRAY['Free Wi-Fi','Lake view','Private villa','Pool','Family rooms'], NULL, ARRAY[]::varchar[],
             'Free cancellation up to 48 hours before check-in. Cancel later or no-show and the first night is charged.',
             'Villa', ARRAY['Weekend getaway','Private villas','Family-friendly'],
             'Lonavala', 'IN', 18.754600, 73.406200, 'seed')
        """
    )
    # Keep the identity sequence past the hand-assigned ids.
    op.execute(
        "SELECT setval(pg_get_serial_sequence('customer_hotels', 'customer_hotel_id'), 13, true)"
    )
    # The same three-tier room ladder 0055 gives every property, for the new ids only.
    op.execute(
        """
        INSERT INTO customer_hotel_rooms
            (hotel_id, code, name, description, bed_type, size_label, max_guests,
             base_price_per_night, meal_plan, cancellation_policy, perks, total_inventory)
        SELECT
            h.customer_hotel_id, r.code, r.name, r.description, r.bed_type, r.size_label,
            r.max_guests, ROUND(h.price_per_night * r.multiplier / 50) * 50, r.meal_plan,
            h.cancellation_policy, r.perks, r.total_inventory
        FROM customer_hotels h
        CROSS JOIN (VALUES
            ('std', 'Superior Room', 'A comfortable room with a city, garden or sea outlook.',
             '1 King or 2 Twin', '28 m²', 2, 1.0, 'Room only',
             ARRAY['Free Wi-Fi','Air conditioning'], 6),
            ('deluxe', 'Deluxe Room', 'A larger room on a higher floor with an upgraded view.',
             '1 King', '34 m²', 3, 1.28, 'Breakfast included',
             ARRAY['Free Wi-Fi','Breakfast included','Upgraded view'], 4),
            ('suite', 'Family Suite', 'A suite with a separate living area, room for the whole family.',
             '1 King + sofa bed', '52 m²', 4, 1.85, 'Half board',
             ARRAY['Free Wi-Fi','Breakfast included','Separate living area','Late checkout'], 2)
        ) AS r(code, name, description, bed_type, size_label, max_guests, multiplier,
               meal_plan, perks, total_inventory)
        WHERE h.customer_hotel_id BETWEEN 7 AND 13
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM customer_hotel_rooms WHERE hotel_id BETWEEN 7 AND 13")
    op.execute("DELETE FROM customer_hotels WHERE customer_hotel_id BETWEEN 7 AND 13")
    op.execute(
        "SELECT setval(pg_get_serial_sequence('customer_hotels', 'customer_hotel_id'), 6, true)"
    )
