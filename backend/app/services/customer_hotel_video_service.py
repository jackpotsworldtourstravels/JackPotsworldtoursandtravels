"""Gallery Videos — read-only demo clips for the hotel Details gallery.

Destination-level (keyed by ``city``), the same shape as the experiences
service. Read-only; every row is demo footage, surfaced as such by the schema.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import CustomerHotel, HotelVideo


def list_for_city(db: Session, city: str | None) -> list[HotelVideo]:
    if not city or not city.strip():
        return []
    stmt = (
        select(HotelVideo)
        .where(HotelVideo.is_active.is_(True), HotelVideo.city == city.strip())
        .order_by(HotelVideo.sort_order, HotelVideo.video_id)
    )
    return list(db.execute(stmt).scalars())


def list_for_hotel(db: Session, hotel_id: int) -> tuple[CustomerHotel | None, list[HotelVideo]]:
    """``(hotel, videos)``; ``hotel`` is None for an unknown/inactive id (→ 404),
    a known hotel with no seeded clips returns ``(hotel, [])`` (empty state)."""
    hotel = db.execute(
        select(CustomerHotel).where(
            CustomerHotel.customer_hotel_id == hotel_id,
            CustomerHotel.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if hotel is None:
        return None, []
    return hotel, list_for_city(db, hotel.city)
