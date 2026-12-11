"""Travel Tips — read-only destination guidance for the hotel Details page (Feature 5).

Tips are DESTINATION-level (keyed by ``city``), so a hotel's tips are simply the
one active row for that hotel's city. This service only reads; it never writes,
prices or books anything. Every row is demo editorial content (``is_demo`` true),
which the schema and UI surface so it is never mistaken for a guarantee.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import CustomerHotel, HotelTravelTip


def get_for_city(db: Session, city: str | None) -> HotelTravelTip | None:
    """The active tips row for a destination, or None when unknown/unseeded."""
    if not city or not city.strip():
        return None
    return db.execute(
        select(HotelTravelTip).where(
            HotelTravelTip.is_active.is_(True),
            HotelTravelTip.city == city.strip(),
        )
    ).scalar_one_or_none()


def get_for_hotel(db: Session, hotel_id: int) -> tuple[CustomerHotel | None, HotelTravelTip | None]:
    """Resolve the hotel, then its city's tips.

    Returns ``(hotel, tip)``. ``hotel`` is None for an unknown/inactive id so the
    router can answer 404; a known hotel with no city or no seeded tips returns
    ``(hotel, None)`` — a legitimate empty state, not an error.
    """
    hotel = db.execute(
        select(CustomerHotel).where(
            CustomerHotel.customer_hotel_id == hotel_id,
            CustomerHotel.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if hotel is None:
        return None, None
    return hotel, get_for_city(db, hotel.city)
