"""Admin hotel catalogue — ``/api/admin/catalogue/hotels/*``. Phase 5 of the B2C
Admin Portal build-out. See ``catalogue_hotel_admin_service`` for what this
reuses (the customer site's own hotel/room tables) and what it refuses
(deleting, and editing the columns a supplier sync overwrites).

Gated on ``catalog.manage`` (Admin only). Every write leaves one line in the
portal activity log, like Phases 1-4.
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.rbac import P, require
from app.models_customer import AdminAuditOutcome, CustomerHotelRoom
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_hotel_inventory_service as inventory
from app.database.session import get_db
from app.models_v2 import User
from app.schemas.catalogue_admin import (
    HotelDetail, HotelListItem, HotelUpdate, RatePlanCreate, RatePlanOut, RatePlanUpdate,
    RoomCreate, RoomOut, RoomUpdate,
)
from app.schemas.pagination import Page
from app.services import catalogue_hotel_admin_service as service
from app.services.catalogue_common import log_change

router = APIRouter(prefix="/api/admin/catalogue/hotels", tags=["admin-catalogue"])

_NO_HOTEL = "No such hotel."
_NO_ROOM = "No such hotel or room."
_MAX_RANGE_DAYS = 400   # a sane cap so one call cannot sweep years of dates


class RoomInventorySet(BaseModel):
    """Set the date-based allotment and/or stop-sell over a date range
    (both ends INCLUSIVE). At least one of ``allotment``/``stop_sell`` is required."""

    start: dt.date
    end: dt.date
    allotment: int | None = Field(default=None, ge=0)
    stop_sell: bool | None = None


def _room_in_hotel(db: Session, hotel_id: int, room_id: int) -> CustomerHotelRoom:
    room = db.get(CustomerHotelRoom, room_id)
    if room is None or room.hotel_id != hotel_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ROOM)
    return room


@router.get("", response_model=Page[HotelListItem], summary="List hotels, including disabled ones",
            description="Requires `catalog.manage` (admin only).")
def list_hotels(
    db: Session = Depends(get_db),
    _: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    search: str | None = Query(None, max_length=120),
    is_active: bool | None = Query(None),
    destination_id: int | None = Query(None),
):
    items, total = service.list_hotels(
        db, page=page, page_size=page_size, search=search, is_active=is_active,
        destination_id=destination_id,
    )
    return Page.build(items, total, page, page_size)


@router.get("/{hotel_id}", response_model=HotelDetail, summary="One hotel with all its rooms",
            description="Requires `catalog.manage` (admin only).",
            responses={404: {"description": _NO_HOTEL}})
def get_hotel(hotel_id: int, db: Session = Depends(get_db), _: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE))):
    hotel = service.get_hotel(db, hotel_id)
    if hotel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_HOTEL)
    return hotel


@router.patch(
    "/{hotel_id}", response_model=HotelDetail, summary="Edit hotel information, amenities, images or visibility",
    description=(
        "Requires `catalog.manage` (admin only). Only the fields sent are written. "
        "A supplier-synced hotel refuses the fields its sync overwrites (409). "
        "Hotel price is not editable — it follows the cheapest active room."
    ),
    responses={404: {"description": _NO_HOTEL}, 409: {"description": "Field owned by the supplier sync."}},
)
def update_hotel(
    hotel_id: int, payload: HotelUpdate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.update_hotel(db, hotel_id, payload.model_dump(exclude_unset=True))
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_HOTEL)
    detail, changed = result
    log_change(db, request, user, action="Hotel updated", reference_id=hotel_id,
               description=f"{user.full_name} updated hotel {detail['name']!r} ({hotel_id}): {', '.join(changed) or 'no change'}")
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel", entity_id=hotel_id, new={"changed": changed},
    )
    db.commit()
    return detail


@router.post("/{hotel_id}/rooms", response_model=RoomOut, status_code=status.HTTP_201_CREATED,
             summary="Add a room type to a hotel", description="Requires `catalog.manage` (admin only).",
             responses={404: {"description": _NO_HOTEL}, 409: {"description": "Room code already used at this hotel."}})
def create_room(
    hotel_id: int, payload: RoomCreate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.create_room(db, hotel_id, payload.model_dump())
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_HOTEL)
    room, _ = result
    log_change(db, request, user, action="Hotel room added", reference_id=hotel_id,
               description=f"{user.full_name} added room {room['name']!r} ({room['code']}) to hotel {hotel_id}")
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.create", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_room", entity_id=hotel_id, new={"room_code": room.get("code")},
    )
    db.commit()
    return room


@router.patch("/{hotel_id}/rooms/{room_id}", response_model=RoomOut, summary="Edit or disable a room",
              description="Requires `catalog.manage` (admin only). Rooms are disabled, never deleted.",
              responses={404: {"description": "No such hotel or room."}})
def update_room(
    hotel_id: int, room_id: int, payload: RoomUpdate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.update_room(db, hotel_id, room_id, payload.model_dump(exclude_unset=True))
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such hotel or room.")
    room, _, changed = result
    log_change(db, request, user, action="Hotel room updated", reference_id=hotel_id,
               description=f"{user.full_name} updated room {room['name']!r} ({room['code']}) of hotel {hotel_id}: {', '.join(changed) or 'no change'}")
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_room", entity_id=hotel_id, new={"room_code": room.get("code"), "changed": changed},
    )
    db.commit()
    return room


# ---------------------------------------------------------------------------
# Rate plans (H2 Phase 2)
# ---------------------------------------------------------------------------
_NO_ROOM_RP = "No such hotel or room."


@router.post(
    "/{hotel_id}/rooms/{room_id}/rate-plans", response_model=RatePlanOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a rate plan to a room",
    description=(
        "Requires `catalog.manage` (admin only). Adds a bookable rate plan "
        "(meal, cancellation terms, price) to a physical room type. The room's "
        "Phase 1 date inventory is shared across all its plans; a plan never "
        "creates separate stock."
    ),
    responses={404: {"description": _NO_ROOM_RP}, 409: {"description": "Rate plan code already used on this room."}},
)
def create_rate_plan(
    hotel_id: int, room_id: int, payload: RatePlanCreate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.create_rate_plan(db, hotel_id, room_id, payload.model_dump())
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ROOM_RP)
    plan, _room = result
    log_change(db, request, user, action="Hotel rate plan added", reference_id=hotel_id,
               description=(f"{user.full_name} added rate plan {plan['name']!r} ({plan['code']}) to "
                            f"room {room_id} of hotel {hotel_id}"))
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.create", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_rate_plan", entity_id=plan["id"],
        new={"room_id": room_id, "code": plan["code"], "price_per_night": str(plan["price_per_night"])},
    )
    db.commit()
    return plan


@router.patch(
    "/{hotel_id}/rooms/{room_id}/rate-plans/{plan_id}", response_model=RatePlanOut,
    summary="Edit, activate or deactivate a rate plan",
    description=(
        "Requires `catalog.manage` (admin only). Edits a rate plan or flips its "
        "`is_active` flag. NEVER rewrites existing bookings — their terms are "
        "frozen in the booking snapshot. The `code` is immutable."
    ),
    responses={404: {"description": _NO_ROOM_RP + " / no such rate plan."}},
)
def update_rate_plan(
    hotel_id: int, room_id: int, plan_id: int, payload: RatePlanUpdate, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.update_rate_plan(db, hotel_id, room_id, plan_id, payload.model_dump(exclude_unset=True))
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ROOM_RP + " / no such rate plan.")
    plan, _room, changed = result
    log_change(db, request, user, action="Hotel rate plan updated", reference_id=hotel_id,
               description=(f"{user.full_name} updated rate plan {plan['name']!r} ({plan['code']}) of "
                            f"room {room_id} of hotel {hotel_id}: {', '.join(changed) or 'no change'}"))
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_rate_plan", entity_id=plan_id,
        new={"code": plan["code"], "changed": changed, "is_active": plan["is_active"]},
    )
    db.commit()
    return plan


@router.delete(
    "/{hotel_id}/rooms/{room_id}/rate-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a never-booked rate plan",
    description=(
        "Requires `catalog.manage` (admin only). Deletes a rate plan ONLY if no "
        "booking has ever used it; a booked plan is refused (409) — deactivate it "
        "instead, so a historical booking's reference is never orphaned."
    ),
    responses={404: {"description": _NO_ROOM_RP + " / no such rate plan."},
               409: {"description": "Rate plan has been booked; deactivate instead."}},
)
def delete_rate_plan(
    hotel_id: int, room_id: int, plan_id: int, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    result = service.delete_rate_plan(db, hotel_id, room_id, plan_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NO_ROOM_RP + " / no such rate plan.")
    log_change(db, request, user, action="Hotel rate plan deleted", reference_id=hotel_id,
               description=f"{user.full_name} deleted rate plan {plan_id} of room {room_id} of hotel {hotel_id}")
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.delete", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_rate_plan", entity_id=plan_id,
    )
    db.commit()


# ---------------------------------------------------------------------------
# Date-based inventory (H2 Phase 1)
# ---------------------------------------------------------------------------
@router.get(
    "/{hotel_id}/rooms/{room_id}/inventory",
    summary="Room inventory calendar for a date range",
    description=(
        "Requires `catalog.manage` (admin only). Per-night allotment, how many are "
        "booked (active reservations), what is available and whether the night is "
        "stop-sold. A night with no override reports the room's static stock as its "
        "allotment. Both ends inclusive; the range is capped at ~13 months."
    ),
    responses={404: {"description": _NO_ROOM}, 400: {"description": "Bad date range."}},
)
def room_inventory(
    hotel_id: int, room_id: int,
    start: dt.date = Query(..., description="First night (YYYY-MM-DD), inclusive."),
    end: dt.date = Query(..., description="Last night (YYYY-MM-DD), inclusive."),
    db: Session = Depends(get_db),
    _: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    room = _room_in_hotel(db, hotel_id, room_id)
    if end < start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "`end` must not be before `start`.")
    if (end - start).days > _MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Range too wide (max {_MAX_RANGE_DAYS} days).")
    return {"room_id": room_id, "nights": inventory.calendar(db, room, start, end)}


@router.put(
    "/{hotel_id}/rooms/{room_id}/inventory",
    summary="Set allotment and/or stop-sell over a date range",
    description=(
        "Requires `catalog.manage` (admin only). Writes a per-night override for "
        "every date in the range (inclusive). Send `allotment` to change the "
        "sellable count, `stop_sell` to close/reopen the night, or both. Existing "
        "bookings are never touched; lowering the allotment below what is already "
        "booked simply shows zero availability. Audited like every catalogue write."
    ),
    responses={404: {"description": _NO_ROOM}, 400: {"description": "Bad request."}},
)
def set_room_inventory(
    hotel_id: int, room_id: int, payload: RoomInventorySet, request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.B2C_CATALOGUE_MANAGE, P.CATALOG_MANAGE)),
):
    room = _room_in_hotel(db, hotel_id, room_id)
    if payload.end < payload.start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "`end` must not be before `start`.")
    if (payload.end - payload.start).days > _MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Range too wide (max {_MAX_RANGE_DAYS} days).")
    if payload.allotment is None and payload.stop_sell is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Send allotment, stop_sell, or both.")

    d = payload.start
    days = 0
    while d <= payload.end:
        if payload.allotment is not None:
            inventory.set_allotment(db, room, d, payload.allotment)
        if payload.stop_sell is not None:
            inventory.set_stop_sell(db, room, d, payload.stop_sell)
        days += 1
        d += dt.timedelta(days=1)

    bits = []
    if payload.allotment is not None:
        bits.append(f"allotment={payload.allotment}")
    if payload.stop_sell is not None:
        bits.append("stop-sell on" if payload.stop_sell else "stop-sell off")
    detail_txt = (
        f"{user.full_name} set inventory on room {room.name!r} ({room_id}) of hotel "
        f"{hotel_id} for {payload.start}..{payload.end} ({days} night(s)): {', '.join(bits)}"
    )
    log_change(db, request, user, action="Hotel room inventory set",
               reference_id=hotel_id, description=detail_txt)
    b2c_audit.record_in_session(
        db, admin=user, action="catalogue.update", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_hotel_room_inventory", entity_id=room_id,
        new={"start": payload.start.isoformat(), "end": payload.end.isoformat(),
             "allotment": payload.allotment, "stop_sell": payload.stop_sell},
    )
    db.commit()
    return {"room_id": room_id, "nights": inventory.calendar(db, room, payload.start, payload.end)}
