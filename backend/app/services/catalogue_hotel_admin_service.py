"""Managing the hotel catalogue for the admin desk — Phase 5 of the B2C Admin
Portal build-out.

NO NEW TABLE, NO SECOND CATALOGUE. This edits ``customer_hotels`` and
``customer_hotel_rooms`` — the same rows the customer site's Hotel Results and
Hotel Details already read through ``customer_hotel_catalog_service``. That
service only ever shows ACTIVE rows, so the desk needs its own reads that also
see the disabled ones; nothing here changes how the customer side selects.

NO DELETE, ANYWHERE. A booking's room line points at ``customer_hotel_rooms``
with ``ON DELETE RESTRICT``, so a room that has ever been sold cannot be
removed, and pretending otherwise for the rooms that happen never to have been
sold would make "remove" mean two different things. Disabling is the one
withdrawal action: the customer site stops offering it, history is untouched.

SUPPLIER-SYNCED HOTELS ARE READ-ONLY WHERE THE SYNC WRITES. A row with
``source='hotelbeds'`` has its name, description, amenities, location and
active flag overwritten on every ``hotelbeds_sync_service`` run ("a sync
refreshes only what it owns"). An admin edit to those columns would look
saved and then vanish at the next sync, which is worse than refusing it, so
they are refused with the reason. Every hotel today is ``source='seed'``.

HOTEL-LEVEL PRICE FOLLOWS THE ROOMS. ``customer_hotels.price_per_night`` is the
"from" price on the results card and equals the cheapest room for every hotel
that has rooms. It is therefore not an editable field: changing a room's price
re-derives it (``_sync_from_price``), so the card can never quote a price no
room sells at.
"""
from __future__ import annotations

import re
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models_customer import (
    CustomerDestination,
    CustomerHotel,
    CustomerHotelBookingRoom,
    CustomerHotelRatePlan,
    CustomerHotelRoom,
    CustomerLocation,
)
from app import hotel_attributes as attrs
from app.services import catalogue_images
from app.services.catalogue_common import blank_to_none, clean_list

#: Columns ``hotelbeds_sync_service._upsert`` writes on every run.
SYNC_OWNED = frozenset({
    "name", "description", "star_rating", "location", "address", "city",
    "amenities", "images", "destination_id", "location_id", "is_active",
})

_ROOM_CODE = re.compile(r"[^a-z0-9]+")


def _destination_names(db: Session, ids: set[int | None]) -> dict[int, str]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return dict(db.execute(
        select(CustomerDestination.customer_destination_id, CustomerDestination.name)
        .where(CustomerDestination.customer_destination_id.in_(ids))
    ).all())


def list_hotels(
    db: Session, *, page: int, page_size: int, search: str | None = None,
    is_active: bool | None = None, destination_id: int | None = None,
) -> tuple[list[dict], int]:
    stmt = select(CustomerHotel)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            CustomerHotel.name.ilike(like), CustomerHotel.location.ilike(like),
            CustomerHotel.city.ilike(like),
        ))
    if is_active is not None:
        stmt = stmt.where(CustomerHotel.is_active.is_(is_active))
    if destination_id is not None:
        stmt = stmt.where(CustomerHotel.destination_id == destination_id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(
        stmt.options(selectinload(CustomerHotel.rooms))
        .order_by(CustomerHotel.name, CustomerHotel.customer_hotel_id)
        .offset((page - 1) * page_size).limit(page_size)
    ))
    names = _destination_names(db, {h.destination_id for h in rows})
    return [{
        "id": h.customer_hotel_id, "name": h.name, "location": h.location, "city": h.city,
        "star_rating": h.star_rating, "price_per_night": h.price_per_night,
        "destination": names.get(h.destination_id), "rooms_total": len(h.rooms),
        "rooms_active": sum(1 for r in h.rooms if r.is_active),
        "is_active": h.is_active, "source": h.source,
    } for h in rows], total


def _get(db: Session, hotel_id: int) -> CustomerHotel | None:
    return db.execute(
        select(CustomerHotel).options(selectinload(CustomerHotel.rooms))
        .where(CustomerHotel.customer_hotel_id == hotel_id)
    ).scalar_one_or_none()


def _room_dict(r: CustomerHotelRoom) -> dict:
    return {
        "id": r.customer_hotel_room_id, "code": r.code, "name": r.name,
        "description": r.description, "bed_type": r.bed_type, "size_label": r.size_label,
        "max_guests": r.max_guests, "base_price_per_night": r.base_price_per_night,
        "meal_plan": r.meal_plan, "cancellation_policy": r.cancellation_policy,
        "perks": list(r.perks or []), "total_inventory": r.total_inventory,
        "is_active": r.is_active,
        "room_view": r.room_view, "room_amenities": list(r.room_amenities or []),
        # H2 Phase 2: all rate plans on the room (active or not), cheapest active
        # first, so the admin can manage inactive plans too.
        "rate_plans": [
            _rate_plan_dict(p) for p in sorted(
                r.rate_plans, key=lambda p: (not p.is_active, p.price_per_night, p.customer_hotel_rate_plan_id)
            )
        ],
    }


def _rate_plan_dict(p: CustomerHotelRatePlan) -> dict:
    return {
        "id": p.customer_hotel_rate_plan_id, "room_id": p.room_id, "code": p.code,
        "name": p.name, "description": p.description, "meal_plan": p.meal_plan,
        "is_refundable": p.is_refundable,
        "free_cancellation_until_hours": p.free_cancellation_until_hours,
        "cancellation_policy": p.cancellation_policy,
        "min_guests": p.min_guests, "max_guests": p.max_guests,
        "price_per_night": p.price_per_night,
        "valid_from": p.valid_from, "valid_to": p.valid_to, "is_active": p.is_active,
    }


def _detail(db: Session, h: CustomerHotel) -> dict:
    location_name = None
    if h.location_id is not None:
        location_name = db.scalar(
            select(CustomerLocation.name).where(CustomerLocation.customer_location_id == h.location_id)
        )
    return {
        "id": h.customer_hotel_id, "name": h.name, "description": h.description,
        "star_rating": h.star_rating, "guest_rating": h.guest_rating,
        "location": h.location, "address": h.address, "city": h.city,
        "price_per_night": h.price_per_night, "amenities": list(h.amenities or []),
        "image_key": h.image_key, "images": list(h.images or []),
        "cancellation_policy": h.cancellation_policy, "is_active": h.is_active,
        "source": h.source, "sync_owned": h.source != "seed",
        "property_type": h.property_type,
        "house_rules": list(h.house_rules or []),
        "booking_preferences": list(h.booking_preferences or []),
        "highlights": list(h.highlights or []),
        "destination_id": h.destination_id,
        "destination_name": _destination_names(db, {h.destination_id}).get(h.destination_id),
        "location_id": h.location_id, "location_name": location_name,
        "created_at": h.created_at,
        "rooms": [_room_dict(r) for r in sorted(h.rooms, key=lambda r: (r.base_price_per_night, r.customer_hotel_room_id))],
    }


def get_hotel(db: Session, hotel_id: int) -> dict | None:
    h = _get(db, hotel_id)
    return _detail(db, h) if h else None


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, message)


def update_hotel(db: Session, hotel_id: int, changes: dict) -> tuple[dict, list[str]] | None:
    """Apply a partial edit. Returns ``(detail, changed_fields)`` or None if no such hotel."""
    h = _get(db, hotel_id)
    if h is None:
        return None

    if h.source != "seed":
        blocked = sorted(SYNC_OWNED.intersection(changes))
        if blocked:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"This hotel is synced from its supplier, which rewrites {', '.join(blocked)} "
                "on every sync — an edit here would not last. Only the fields the sync does not "
                "touch can be changed.",
            )

    values: dict = {}
    for field in ("name", "location"):
        if field in changes:
            v = blank_to_none(changes[field])
            if v is None:
                raise _unprocessable(f"{field.title()} cannot be empty.")
            values[field] = v
    for field in ("description", "address", "city", "cancellation_policy"):
        if field in changes:
            values[field] = blank_to_none(changes[field])
    if "star_rating" in changes:
        if changes["star_rating"] is None:
            raise _unprocessable("Star rating cannot be cleared.")
        values["star_rating"] = changes["star_rating"]
    if "is_active" in changes:
        if changes["is_active"] is None:
            raise _unprocessable("is_active must be true or false.")
        values["is_active"] = changes["is_active"]
    if "amenities" in changes:
        values["amenities"] = clean_list(changes["amenities"], label="amenity", max_len=120)
    if "image_key" in changes:
        values["image_key"] = catalogue_images.validate_key("hotel", changes["image_key"])
    if "images" in changes:
        keys: list[str] = []
        for k in changes["images"] or []:
            k = catalogue_images.validate_key("hotel", k)
            if k and k not in keys:
                keys.append(k)
        values["images"] = keys

    # -- Structured attributes (0105). NOT in SYNC_OWNED, so editable on a
    #    supplier-synced hotel too — the sync never writes them. Each value is
    #    canonicalised against its vocabulary; an unsupported one is a 422.
    #    ``highlights`` is free editorial text (dedup/strip only, no vocab). ---
    try:
        if "property_type" in changes:
            values["property_type"] = attrs.clean_scalar(
                changes["property_type"], attrs.PROPERTY_TYPES, field="Property type")
        if "house_rules" in changes:
            values["house_rules"] = attrs.clean_list(
                changes["house_rules"], attrs.HOUSE_RULES, field="House rules")
        if "booking_preferences" in changes:
            values["booking_preferences"] = attrs.clean_list(
                changes["booking_preferences"], attrs.BOOKING_PREFERENCES, field="Booking preferences")
    except attrs.HotelAttributeError as exc:
        raise _unprocessable(str(exc)) from exc
    if "highlights" in changes:
        values["highlights"] = clean_list(changes["highlights"], label="highlight", max_len=160)

    # -- Geography: the location must sit inside the destination ------------
    if "destination_id" in changes or "location_id" in changes:
        dest_id = changes["destination_id"] if "destination_id" in changes else h.destination_id
        loc_id = changes["location_id"] if "location_id" in changes else h.location_id
        if dest_id is not None and db.get(CustomerDestination, dest_id) is None:
            raise _unprocessable("No such destination.")
        if loc_id is not None:
            loc = db.get(CustomerLocation, loc_id)
            if loc is None:
                raise _unprocessable("No such location.")
            if dest_id is None:
                dest_id = loc.destination_id
            elif loc.destination_id != dest_id:
                raise _unprocessable("That location is not inside the chosen destination.")
        # Moving to another destination without naming a location clears the
        # old one rather than leaving it pointing at the wrong place.
        if "destination_id" in changes and "location_id" not in changes and h.location_id is not None:
            old = db.get(CustomerLocation, h.location_id)
            if old is None or old.destination_id != dest_id:
                loc_id = None
        values["destination_id"] = dest_id
        values["location_id"] = loc_id

    for k, v in values.items():
        setattr(h, k, v)
    db.flush()
    return _detail(db, h), sorted(values)


# --------------------------------------------------------------------------- #
# Rooms
# --------------------------------------------------------------------------- #

def _sync_from_price(h: CustomerHotel) -> None:
    """Keep the card's "from" price equal to the cheapest ACTIVE room.

    Left alone when no room is active or the hotel is supplier-synced (whose
    price of 0 means "no price to show", never "free") — it must not be
    rewritten to a number the rooms no longer justify.
    """
    if h.source != "seed":
        return
    active = [Decimal(str(r.base_price_per_night)) for r in h.rooms if r.is_active]
    if active:
        h.price_per_night = min(active)


def create_room(db: Session, hotel_id: int, data: dict) -> tuple[dict, dict] | None:
    h = _get(db, hotel_id)
    if h is None:
        return None
    code = _ROOM_CODE.sub("-", data["code"].lower()).strip("-")[:20]
    if not code:
        raise _unprocessable("Room code must contain letters or numbers.")
    if any(r.code == code for r in h.rooms):
        raise HTTPException(status.HTTP_409_CONFLICT, f"This hotel already has a room with code {code!r}.")
    try:
        room_view = attrs.clean_scalar(data.get("room_view"), attrs.ROOM_VIEWS, field="Room view")
        room_amenities = attrs.clean_list(data.get("room_amenities"), attrs.ROOM_AMENITIES, field="Room amenities")
    except attrs.HotelAttributeError as exc:
        raise _unprocessable(str(exc)) from exc
    room = CustomerHotelRoom(
        hotel_id=h.customer_hotel_id, code=code, name=data["name"].strip(),
        description=blank_to_none(data.get("description")), bed_type=blank_to_none(data.get("bed_type")),
        size_label=blank_to_none(data.get("size_label")), max_guests=data["max_guests"],
        base_price_per_night=data["base_price_per_night"], meal_plan=data["meal_plan"].strip(),
        cancellation_policy=blank_to_none(data.get("cancellation_policy")),
        perks=clean_list(data.get("perks"), label="perk", max_len=60),
        total_inventory=data["total_inventory"], is_active=data["is_active"],
        room_view=room_view, room_amenities=room_amenities,
    )
    db.add(room)
    db.flush()
    db.refresh(h, attribute_names=["rooms"])
    _sync_from_price(h)
    db.flush()
    return _room_dict(room), _detail(db, h)


def update_room(db: Session, hotel_id: int, room_id: int, changes: dict) -> tuple[dict, dict, list[str]] | None:
    h = _get(db, hotel_id)
    if h is None:
        return None
    # Scoped to the hotel, as customer_hotel_catalog_service.get_room does: a
    # room id from another property must not be editable through this one.
    room = next((r for r in h.rooms if r.customer_hotel_room_id == room_id), None)
    if room is None:
        return None
    values: dict = {}
    for f in ("description", "bed_type", "size_label", "cancellation_policy"):
        if f in changes:
            values[f] = blank_to_none(changes[f])
    for f in ("name", "meal_plan"):
        if f in changes:
            v = blank_to_none(changes[f])
            if v is None:
                raise _unprocessable(f"{f.replace('_', ' ').title()} cannot be empty.")
            values[f] = v
    for f in ("max_guests", "base_price_per_night", "total_inventory", "is_active"):
        if f in changes:
            if changes[f] is None:
                raise _unprocessable(f"{f.replace('_', ' ')} cannot be cleared.")
            values[f] = changes[f]
    if "perks" in changes:
        values["perks"] = clean_list(changes["perks"], label="perk", max_len=60)
    try:
        if "room_view" in changes:
            values["room_view"] = attrs.clean_scalar(
                changes["room_view"], attrs.ROOM_VIEWS, field="Room view")
        if "room_amenities" in changes:
            values["room_amenities"] = attrs.clean_list(
                changes["room_amenities"], attrs.ROOM_AMENITIES, field="Room amenities")
    except attrs.HotelAttributeError as exc:
        raise _unprocessable(str(exc)) from exc
    for k, v in values.items():
        setattr(room, k, v)
    db.flush()
    _sync_from_price(h)
    db.flush()
    return _room_dict(room), _detail(db, h), sorted(values)


# ---------------------------------------------------------------------------
# Rate plans (H2 Phase 2)
# ---------------------------------------------------------------------------
_RATE_CODE = re.compile(r"[^A-Za-z0-9]+")


def _room_in_hotel(h: CustomerHotel, room_id: int) -> CustomerHotelRoom | None:
    return next((r for r in h.rooms if r.customer_hotel_room_id == room_id), None)


def _check_occupancy(min_g, max_g) -> None:
    if min_g is not None and max_g is not None and max_g < min_g:
        raise _unprocessable("Maximum guests cannot be less than minimum guests.")


def _check_validity(valid_from, valid_to) -> None:
    if valid_from is not None and valid_to is not None and valid_to < valid_from:
        raise _unprocessable("`valid_to` cannot be before `valid_from`.")


def create_rate_plan(db: Session, hotel_id: int, room_id: int, data: dict) -> tuple[dict, dict] | None:
    """Add a rate plan to a room. Returns ``(plan, room_detail)`` or None if the
    hotel or room does not exist. Raises a named 4xx on a duplicate code or
    incoherent occupancy/validity."""
    h = _get(db, hotel_id)
    if h is None:
        return None
    room = _room_in_hotel(h, room_id)
    if room is None:
        return None
    code = _RATE_CODE.sub("-", (data["code"] or "").strip().upper()).strip("-")[:30]
    if not code:
        raise _unprocessable("Rate plan code must contain letters or numbers.")
    if any(p.code == code for p in room.rate_plans):
        raise HTTPException(status.HTTP_409_CONFLICT, f"This room already has a rate plan with code {code!r}.")
    _check_occupancy(data.get("min_guests"), data.get("max_guests"))
    _check_validity(data.get("valid_from"), data.get("valid_to"))
    plan = CustomerHotelRatePlan(
        room_id=room.customer_hotel_room_id, code=code, name=data["name"].strip(),
        description=blank_to_none(data.get("description")),
        meal_plan=(data.get("meal_plan") or "Room only").strip(),
        is_refundable=bool(data.get("is_refundable", False)),
        free_cancellation_until_hours=data.get("free_cancellation_until_hours"),
        cancellation_policy=blank_to_none(data.get("cancellation_policy")),
        min_guests=data.get("min_guests"), max_guests=data.get("max_guests"),
        price_per_night=data["price_per_night"],
        valid_from=data.get("valid_from"), valid_to=data.get("valid_to"),
        is_active=bool(data.get("is_active", True)),
    )
    db.add(plan)
    db.flush()
    db.refresh(room, attribute_names=["rate_plans"])
    return _rate_plan_dict(plan), _room_dict(room)


def update_rate_plan(
    db: Session, hotel_id: int, room_id: int, plan_id: int, changes: dict,
) -> tuple[dict, dict, list[str]] | None:
    """Edit / activate / deactivate a rate plan. ``code`` is immutable (a booking
    snapshot recorded it). Returns ``(plan, room_detail, changed_fields)`` or None
    if hotel/room/plan not found. Editing NEVER touches existing bookings — their
    terms are frozen in the booking-room snapshot."""
    h = _get(db, hotel_id)
    if h is None:
        return None
    room = _room_in_hotel(h, room_id)
    if room is None:
        return None
    plan = next((p for p in room.rate_plans if p.customer_hotel_rate_plan_id == plan_id), None)
    if plan is None:
        return None

    values: dict = {}
    for f in ("description", "cancellation_policy"):
        if f in changes:
            values[f] = blank_to_none(changes[f])
    for f in ("name", "meal_plan"):
        if f in changes:
            v = blank_to_none(changes[f])
            if v is None:
                raise _unprocessable(f"{f.replace('_', ' ').title()} cannot be empty.")
            values[f] = v
    for f in ("is_refundable", "price_per_night", "is_active"):
        if f in changes:
            if changes[f] is None:
                raise _unprocessable(f"{f.replace('_', ' ')} cannot be cleared.")
            values[f] = changes[f]
    # Nullable fields: an explicit null clears them.
    for f in ("free_cancellation_until_hours", "min_guests", "max_guests", "valid_from", "valid_to"):
        if f in changes:
            values[f] = changes[f]

    _check_occupancy(values.get("min_guests", plan.min_guests), values.get("max_guests", plan.max_guests))
    _check_validity(values.get("valid_from", plan.valid_from), values.get("valid_to", plan.valid_to))

    for k, v in values.items():
        setattr(plan, k, v)
    db.flush()
    return _rate_plan_dict(plan), _room_dict(room), sorted(values)


def delete_rate_plan(db: Session, hotel_id: int, room_id: int, plan_id: int) -> bool | None:
    """Delete a rate plan, but ONLY if no booking has ever used it. A plan
    referenced by a booking snapshot is refused (409) — deactivate it instead —
    so a historical booking's ``rate_plan_id`` reference is never orphaned by a
    destructive delete. Returns True on delete, None if hotel/room/plan not found."""
    h = _get(db, hotel_id)
    if h is None:
        return None
    room = _room_in_hotel(h, room_id)
    if room is None:
        return None
    plan = next((p for p in room.rate_plans if p.customer_hotel_rate_plan_id == plan_id), None)
    if plan is None:
        return None
    referenced = db.scalar(
        select(func.count()).select_from(CustomerHotelBookingRoom).where(
            CustomerHotelBookingRoom.rate_plan_id == plan_id
        )
    )
    if referenced:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This rate plan has been booked and cannot be deleted; deactivate it instead.",
        )
    db.delete(plan)
    db.flush()
    return True
