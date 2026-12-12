"""The hotel catalogue: properties, their rooms, and what can be added to a stay.

THIS IS A STAND-IN, AND SAYS SO — same seam ``customer_catalog_service.py``
already documents for flights. There is no channel manager and no real supplier
behind this portal yet. ``customer_hotels``/``customer_hotel_rooms`` (migration
0055) hold exactly the properties ``SAMPLE_HOTELS`` always showed, seeded once;
this module only reads them. When a real supplier lands, it replaces the
bodies of :func:`list_hotels` and :func:`get_hotel` and nothing else moves —
the router, the pricing service and the frontend are already reading through
this seam.

WHY ADD-ONS ARE HARD-CODED HERE RATHER THAN A TABLE. Four items
(breakfast/transfer/late checkout/insurance) that never change price is not
worth a table and a migration; ``_FLIGHT_ADDONS`` in
``customer_catalog_service.py`` made the same call for the same reason before
a real SSR feed existed. Kept in this file, not that one, so nothing about
hotels is read through a flight-named module.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models_customer import CustomerHotel, CustomerHotelRoom
from app.services import airport_coordinates as airports

#: All four are billed once per booking, not per guest — a room only gets one
#: breakfast spread and one late checkout, however many people are in it.
_HOTEL_ADDONS = {
    "meal": [
        {"code": "breakfast", "name": "Daily breakfast", "price": 750,
         "description": "A full breakfast spread for the length of your stay.", "per": "booking"},
    ],
    "service": [
        {"code": "airportpick", "name": "Airport pickup", "price": 1250,
         "description": "A private transfer from the airport to the property.", "per": "booking"},
        {"code": "latecheckout", "name": "Late checkout", "price": 900,
         "description": "Check out by 6 PM instead of the standard time.", "per": "booking"},
        {"code": "insurance", "name": "Travel insurance", "price": 899,
         "description": "Trip cancellation and medical cover.", "per": "booking"},
    ],
}


def list_hotels(db: Session) -> list[CustomerHotel]:
    """Every active property — what the Hotel Results grid renders.

    Filtering by destination/price band stays client-side, matching how
    flights work: the sample-sized catalogue is fetched once and narrowed in
    the browser, which is also why there is no ``destination`` parameter here.

    Rooms are eager-loaded because ``HotelSearchResult`` carries two fields
    derived from them (``meal_plans``, and the room set behind the results
    card's meal badge). Serialising N properties would otherwise issue N extra
    queries — the classic N+1 — for data every row needs.
    """
    return list(
        db.execute(
            select(CustomerHotel)
            .options(selectinload(CustomerHotel.rooms))
            .where(CustomerHotel.is_active.is_(True))
            .order_by(CustomerHotel.customer_hotel_id)
        ).scalars()
    )


#: The sorts the search endpoint offers. A key the client does not send falls
#: through to the stable id order, so an unknown ``sort`` is ignored, never an error.
_SORTS = {
    "price_asc": CustomerHotel.price_per_night.asc(),
    "price_desc": CustomerHotel.price_per_night.desc(),
    "stars": CustomerHotel.star_rating.desc(),
    "rating": CustomerHotel.guest_rating.desc(),
}


def _attach_nearest_airport(hotels: list[CustomerHotel]) -> list[CustomerHotel]:
    """Stamp each property with its nearest sold airport (or None) as a transient
    attribute the result schema reads. Computed here, once per row, from the
    property's own coordinates — the row carries no distance it cannot justify."""
    for h in hotels:
        h.nearest_airport = airports.nearest_airport(h.latitude, h.longitude)
    return hotels


def search_hotels(
    db: Session,
    *,
    q: str | None = None,
    destination_id: int | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    sort: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> list[CustomerHotel]:
    """Active properties narrowed server-side — the real-search upgrade behind H3.1.

    Every argument is optional, and with none supplied this returns exactly what
    :func:`list_hotels` always did (every active property, id order) plus the H3
    geography fields — so the existing results page is unchanged while the new
    Smart Search, map viewport and pagination have a server to talk to.

      * ``q``             free text matched against name/location/city (ILIKE).
      * ``destination_id`` the geography filter (migration 0072's link).
      * ``bbox``          (min_lng, min_lat, max_lng, max_lat) map-viewport filter.
                          Rows with no coordinates are EXCLUDED here on purpose:
                          the viewport is a question about the map, and a hotel
                          with no point is not on the map. The list view does not
                          pass a bbox, so it never loses those rows.
      * ``sort``          one of ``_SORTS``; anything else keeps the id order.
      * ``limit``/``offset`` pagination; omitted means the whole (narrowed) set,
                          preserving the current fetch-all behaviour by default.

    ``rooms`` is eager-loaded for the same reason :func:`list_hotels` does it — the
    row's derived fields (meal plans, facets) read them, so leaving it lazy would
    reintroduce the N+1 this seam was built to avoid.
    """
    stmt = (
        select(CustomerHotel)
        .options(selectinload(CustomerHotel.rooms))
        .where(CustomerHotel.is_active.is_(True))
    )
    if destination_id is not None:
        stmt = stmt.where(CustomerHotel.destination_id == destination_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            CustomerHotel.name.ilike(like),
            CustomerHotel.location.ilike(like),
            CustomerHotel.city.ilike(like),
        ))
    if bbox is not None:
        min_lng, min_lat, max_lng, max_lat = bbox
        stmt = stmt.where(
            CustomerHotel.latitude.is_not(None),
            CustomerHotel.longitude.is_not(None),
            CustomerHotel.latitude >= min_lat,
            CustomerHotel.latitude <= max_lat,
            CustomerHotel.longitude >= min_lng,
            CustomerHotel.longitude <= max_lng,
        )
    stmt = stmt.order_by(_SORTS.get(sort or "", CustomerHotel.customer_hotel_id))
    if limit is not None:
        stmt = stmt.limit(limit).offset(offset or 0)
    return _attach_nearest_airport(list(db.execute(stmt).scalars()))


def get_hotel(db: Session, hotel_id: int) -> CustomerHotel | None:
    """One property with its rooms and their rate plans — the Hotel Details step.

    Rate plans (H2 Phase 2) are eager-loaded so ``RoomOption.rate_plans`` (read
    from the ``active_rate_plans`` property) serialises without an N+1 or a
    lazy-load after the session closes."""
    return db.execute(
        select(CustomerHotel)
        .options(selectinload(CustomerHotel.rooms).selectinload(CustomerHotelRoom.rate_plans))
        .where(CustomerHotel.customer_hotel_id == hotel_id, CustomerHotel.is_active.is_(True))
    ).scalar_one_or_none()


def get_room(db: Session, hotel_id: int, room_id: int) -> CustomerHotelRoom | None:
    """One room, scoped to the property it belongs to.

    Scoped rather than looked up by id alone: a room id from a different
    hotel must not be sellable against this one just because both are
    integers a client could type.
    """
    return db.execute(
        select(CustomerHotelRoom).where(
            CustomerHotelRoom.customer_hotel_room_id == room_id,
            CustomerHotelRoom.hotel_id == hotel_id,
            CustomerHotelRoom.is_active.is_(True),
        )
    ).scalar_one_or_none()


def addons() -> dict:
    return {
        "meal": [dict(a) for a in _HOTEL_ADDONS["meal"]],
        "service": [dict(a) for a in _HOTEL_ADDONS["service"]],
    }


def find_addon(code: str) -> dict | None:
    for group in ("meal", "service"):
        for item in _HOTEL_ADDONS[group]:
            if item["code"] == code:
                return {**item, "addon_type": group, "price": Decimal(str(item["price"]))}
    return None
