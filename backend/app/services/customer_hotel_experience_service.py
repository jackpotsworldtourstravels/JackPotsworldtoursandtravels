"""Activities & Experiences — read-only demo content for the hotel Details page.

Experiences are DESTINATION-level (keyed by ``city``), so a hotel's experiences
are simply the active rows for that hotel's city, ordered for display. This
service only reads; it never writes, prices or books anything. Every row it
returns is demo content (``is_demo`` is true for all seeded rows), which the
schema and UI surface so it can never be mistaken for live supplier inventory.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import CustomerHotel, HotelExperience


#: Display order + human labels for the six categories. The order here is the
#: order the detail page shows the groups in; the ``category`` CHECK constraint
#: in migration 0121 is the single source of which codes are legal.
CATEGORY_LABELS: list[tuple[str, str]] = [
    ("sightseeing", "Sightseeing Tours"),
    ("city", "City Experiences"),
    ("adventure", "Adventure Activities"),
    ("spa", "Spa & Wellness"),
    ("attraction", "Local Attractions"),
    ("family", "Family Experiences"),
]
_LABEL = dict(CATEGORY_LABELS)


def group(rows: list[HotelExperience]) -> list[dict]:
    """Bucket a flat, ordered list into category groups for display.

    Only categories that actually have rows are returned, in the canonical
    :data:`CATEGORY_LABELS` order. Pure and side-effect free, so it is unit
    tested directly against plain objects.
    """
    buckets: dict[str, list[HotelExperience]] = {}
    for r in rows:
        buckets.setdefault(r.category, []).append(r)
    out: list[dict] = []
    for code, label in CATEGORY_LABELS:
        if buckets.get(code):
            out.append({"category": code, "label": label, "experiences": buckets[code]})
    return out


def list_for_city(db: Session, city: str | None) -> list[HotelExperience]:
    """Active experiences for a destination, in display order. Empty when the
    city is unknown or has no seeded content — the caller shows an empty state."""
    if not city or not city.strip():
        return []
    stmt = (
        select(HotelExperience)
        .where(
            HotelExperience.is_active.is_(True),
            HotelExperience.city == city.strip(),
        )
        .order_by(HotelExperience.sort_order, HotelExperience.experience_id)
    )
    return list(db.execute(stmt).scalars())


def list_for_hotel(db: Session, hotel_id: int) -> tuple[CustomerHotel | None, list[HotelExperience]]:
    """Resolve the hotel, then its city's experiences.

    Returns ``(hotel, rows)``. ``hotel`` is ``None`` when the id is unknown or the
    property is inactive, so the router can answer 404 rather than an empty list
    that would hide a bad id. A known hotel with no city (or no seeded content)
    returns ``(hotel, [])`` — a legitimate empty state, not an error.
    """
    hotel = db.execute(
        select(CustomerHotel).where(
            CustomerHotel.customer_hotel_id == hotel_id,
            CustomerHotel.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if hotel is None:
        return None, []
    return hotel, list_for_city(db, hotel.city)
