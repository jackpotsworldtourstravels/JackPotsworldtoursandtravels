"""Room rate plans — resolution, validation and the booked snapshot (H2 Phase 2).

A rate plan is a bookable option on a PHYSICAL room type: Room Only, Breakfast
Included, Flexible Stay. The room is the unit of inventory; the plan decides the
meal, the cancellation terms and the price. All plans for a room share that
room's Phase 1 per-date stock (reservations key on ``room_id``), so a plan never
creates a separate physical room and cross-plan bookings contend for the same
nights.

THE ONE PLACE that turns "this room + this chosen plan id" into the effective,
authoritative terms — and the one place that builds the immutable snapshot
written onto the booked room. A room with no plans, or a request that names no
plan, resolves to an IMPLICIT DEFAULT built from the room's own fields, so every
property and every existing client keeps working unchanged.

DEADLINES. Free-cancellation deadlines are anchored to the hotel's local day.
Every property on this platform is in India (prices are INR, tax is the Indian
12%), so the hotel-local timezone is IST — a fixed +05:30 with no DST, needing no
tz database. The deadline is computed as an ABSOLUTE instant at booking time from
the check-in date and the plan's "hours before check-in", then frozen on the
booking, so it can never drift if config or the clock's interpretation changes.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models_customer import CustomerHotelRatePlan, CustomerHotelRoom

#: India Standard Time — fixed +05:30 (India observes no DST), so no tzdata needed.
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
#: The hotel-local hour we treat as check-in when anchoring a deadline. A guest
#: arrives in the afternoon; 14:00 is the standard Indian hotel check-in.
STANDARD_CHECKIN_HOUR = 14

_DEFAULT_CODE = "DEFAULT"


class RatePlanError(ValueError):
    """A chosen rate plan does not exist, is not on this room, is inactive, is
    out of its validity window, or does not permit the party."""


def free_cancellation_deadline(check_in: dt.date, hours: int | None) -> dt.datetime | None:
    """The absolute UTC instant free cancellation closes, or None.

    ``hours`` is how many hours before check-in the window shuts. Check-in is a
    date; we anchor it to :data:`STANDARD_CHECKIN_HOUR` in IST (the hotel's local
    day), subtract ``hours``, and return UTC. None hours → no deadline.
    """
    if hours is None:
        return None
    checkin_local = dt.datetime(
        check_in.year, check_in.month, check_in.day, STANDARD_CHECKIN_HOUR, 0, 0, tzinfo=IST,
    )
    return (checkin_local - dt.timedelta(hours=int(hours))).astimezone(dt.timezone.utc)


def default_plan(room: CustomerHotelRoom) -> dict:
    """The implicit default for a room with no explicit plan (or a request that
    names none): its own meal, policy and base price. ``rate_plan_id`` is None —
    this plan is not a row, it is the room selling as it always has.

    ``is_refundable`` is left None (unknown): the room's cancellation policy is
    free text, and B2C cancellation already routes to the maker-checker desk
    regardless, so we record the policy for the desk and assert nothing.
    """
    return {
        "rate_plan_id": None,
        "code": _DEFAULT_CODE,
        "name": room.meal_plan or "Standard rate",
        "meal_plan": room.meal_plan or "Room only",
        "is_refundable": None,
        "free_cancellation_until_hours": None,
        "cancellation_policy": room.cancellation_policy,
        "price_per_night": Decimal(str(room.base_price_per_night)),
    }


def resolve(
    db: Session,
    room: CustomerHotelRoom,
    rate_plan_id: int | None,
    *,
    check_in: dt.date,
    check_out: dt.date,
    guests_in_room: int | None = None,
) -> dict:
    """Turn a (room, chosen plan id) into the effective, validated terms.

    ``rate_plan_id`` None → the implicit default (always allowed; this is how
    every pre-Phase-2 client books). A real id is validated: it must belong to
    THIS room, be active, cover the whole stay's nights within its validity
    window, and permit ``guests_in_room`` when occupancy limits are set. Raises
    :class:`RatePlanError` otherwise. The returned dict includes the absolute
    ``free_cancellation_deadline`` for the snapshot.
    """
    if rate_plan_id is None:
        resolved = default_plan(room)
    else:
        plan = db.get(CustomerHotelRatePlan, rate_plan_id)
        if plan is None or plan.room_id != room.customer_hotel_room_id:
            raise RatePlanError("That rate plan is not available on this room.")
        if not plan.is_active:
            raise RatePlanError(f"The rate plan '{plan.name}' is no longer available.")
        last_night = check_out - dt.timedelta(days=1)
        if plan.valid_from is not None and check_in < plan.valid_from:
            raise RatePlanError(
                f"The rate plan '{plan.name}' is not available for these dates."
            )
        if plan.valid_to is not None and last_night > plan.valid_to:
            raise RatePlanError(
                f"The rate plan '{plan.name}' is not available for these dates."
            )
        if guests_in_room is not None:
            if plan.min_guests is not None and guests_in_room < plan.min_guests:
                raise RatePlanError(
                    f"The rate plan '{plan.name}' needs at least {plan.min_guests} guest(s)."
                )
            if plan.max_guests is not None and guests_in_room > plan.max_guests:
                raise RatePlanError(
                    f"The rate plan '{plan.name}' allows at most {plan.max_guests} guest(s)."
                )
        resolved = {
            "rate_plan_id": plan.customer_hotel_rate_plan_id,
            "code": plan.code,
            "name": plan.name,
            "meal_plan": plan.meal_plan,
            "is_refundable": bool(plan.is_refundable),
            "free_cancellation_until_hours": plan.free_cancellation_until_hours,
            "cancellation_policy": plan.cancellation_policy,
            "price_per_night": Decimal(str(plan.price_per_night)),
        }

    resolved["currency"] = "INR"
    resolved["free_cancellation_deadline"] = (
        free_cancellation_deadline(check_in, resolved["free_cancellation_until_hours"])
        if resolved.get("is_refundable") else None
    )
    return resolved


def booked_snapshot(resolved: dict, *, base_price_per_night, selling_price_per_night,
                    markup: dict | None, tax_rate: str, nights: int) -> dict:
    """The immutable JSON frozen onto the booked room — everything needed to
    reproduce the booked price and terms, independent of any later plan edit."""
    deadline = resolved.get("free_cancellation_deadline")
    return {
        "rate_plan_id": resolved.get("rate_plan_id"),
        "code": resolved.get("code"),
        "name": resolved.get("name"),
        "meal_plan": resolved.get("meal_plan"),
        "is_refundable": resolved.get("is_refundable"),
        "free_cancellation_until_hours": resolved.get("free_cancellation_until_hours"),
        "free_cancellation_deadline": deadline.isoformat() if deadline else None,
        "cancellation_policy": resolved.get("cancellation_policy"),
        "currency": resolved.get("currency", "INR"),
        "nights": nights,
        "base_price_per_night": str(base_price_per_night),
        "selling_price_per_night": str(selling_price_per_night),
        "markup": markup or {},
        "tax_rate": tax_rate,
    }
