"""Date-based hotel room inventory and atomic reservation (H2 Phase 1).

THE ONE PLACE THAT DECIDES WHETHER A ROOM IS AVAILABLE and the one place that
takes it. Availability for a (room, night) is::

    allotment(room, night)  −  Σ quantity of ACTIVE reservations(room, night)

where ``allotment`` is the ``customer_hotel_room_inventory`` row for that night
(or the room's static ``total_inventory`` when no row exists yet), and an ACTIVE
reservation is one that is ``confirmed`` or ``held`` with a future ``expires_at``.
``stop_sell`` forces availability to zero.

CONCURRENCY. :func:`reserve` locks the supply row (``customer_hotel_room_inventory``)
``FOR UPDATE`` *before* it reads the consumption sum, for every (room, night) in
the stay, in a deterministic (room_id, date) order. Two bookings racing for the
last room therefore serialise: the loser re-reads the sum only after the winner's
row is committed and sees the night full. Multi-room stays reserve every night or
none — a single failing night raises and the caller's transaction rolls the whole
booking (and its other held nights) back. ``SELECT ... FOR UPDATE`` is a no-op on
SQLite, so the unit suite proves the logic and the PostgreSQL suite proves the lock.

CHECK-OUT IS EXCLUSIVE. A 10→13 stay consumes the nights of the 10th, 11th and
12th (see :func:`stay_dates`).
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models_customer import (
    CustomerHotelBookingReservation,
    CustomerHotelRoom,
    CustomerHotelRoomInventory,
)

_HELD = "held"
_CONFIRMED = "confirmed"
_RELEASED = "released"


class HotelInventoryUnavailable(Exception):
    """A requested room is sold out (or stop-sold) for one or more nights.

    Carries the first offending ``room_id``/``stay_date`` and how many were
    available, so the caller can return a controlled, specific message.
    """

    def __init__(self, room_id: int, stay_date: dt.date, requested: int, available: int,
                 room_name: str | None = None):
        self.room_id = room_id
        self.stay_date = stay_date
        self.requested = requested
        self.available = available
        self.room_name = room_name
        label = room_name or f"room {room_id}"
        if available <= 0:
            msg = f"{label} is sold out for {stay_date:%d %b %Y}."
        else:
            msg = (f"Only {available} of {label} left for {stay_date:%d %b %Y} "
                   f"(you asked for {requested}).")
        super().__init__(msg)


class HotelReservationUnfulfillable(Exception):
    """A held/paid booking's nights can no longer ALL be confirmed — an expired
    hold was taken by another booking (or the allotment was cut below it) while
    this booking's payment was in flight. The confirmer must NOT mark the booking
    confirmed; it preserves the captured payment and routes it to refund review.
    Carries the first offending room/date and how many are now free."""

    def __init__(self, hotel_booking_id: int, room_id: int, stay_date: dt.date,
                 requested: int, available: int):
        self.hotel_booking_id = hotel_booking_id
        self.room_id = room_id
        self.stay_date = stay_date
        self.requested = requested
        self.available = available
        super().__init__(
            f"booking {hotel_booking_id}: room {room_id} on {stay_date:%d %b %Y} can no "
            f"longer be confirmed (need {requested}, {available} available)."
        )


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _hold_expiry() -> dt.datetime:
    return _now() + dt.timedelta(minutes=max(1, int(settings.hotel_reservation_hold_minutes)))


def stay_dates(check_in: dt.date, check_out: dt.date) -> list[dt.date]:
    """The nights a stay consumes — check-in inclusive, check-out EXCLUSIVE.

    10→13 → [10, 11, 12]. A zero/negative span yields no nights; callers that
    require at least one night validate that separately (the pricing layer does).
    """
    nights = (check_out - check_in).days
    return [check_in + dt.timedelta(days=i) for i in range(max(0, nights))]


# ---------------------------------------------------------------------------
# Reads (no lock) — availability for display / pre-checks
# ---------------------------------------------------------------------------
def _active_filter():
    now = _now()
    return or_(
        CustomerHotelBookingReservation.status == _CONFIRMED,
        and_(
            CustomerHotelBookingReservation.status == _HELD,
            CustomerHotelBookingReservation.expires_at > now,
        ),
    )


def _consumption(db: Session, room_id: int, stay_date: dt.date,
                 *, exclude_booking_id: int | None = None) -> int:
    """Active (confirmed or unexpired-held) quantity for a (room, night).

    ``exclude_booking_id`` leaves out one booking's own rows — used by
    :func:`confirm_reservations` so a booking is never counted against itself
    (keeps confirmation idempotent and measures only what OTHERS have taken)."""
    q = select(func.coalesce(func.sum(CustomerHotelBookingReservation.quantity), 0)).where(
        CustomerHotelBookingReservation.room_id == room_id,
        CustomerHotelBookingReservation.stay_date == stay_date,
        _active_filter(),
    )
    if exclude_booking_id is not None:
        q = q.where(CustomerHotelBookingReservation.hotel_booking_id != exclude_booking_id)
    return int(db.execute(q).scalar_one())


def _allotment_for(db: Session, room: CustomerHotelRoom, stay_date: dt.date) -> tuple[int, bool]:
    """(allotment, stop_sell) for a (room, night): the inventory row if present,
    else the room's static ``total_inventory`` and not stop-sold."""
    row = db.execute(
        select(CustomerHotelRoomInventory).where(
            CustomerHotelRoomInventory.room_id == room.customer_hotel_room_id,
            CustomerHotelRoomInventory.stay_date == stay_date,
        )
    ).scalar_one_or_none()
    if row is None:
        return int(room.total_inventory), False
    return int(row.allotment), bool(row.stop_sell)


def available_on(db: Session, room: CustomerHotelRoom, stay_date: dt.date) -> int:
    allotment, stop_sell = _allotment_for(db, room, stay_date)
    if stop_sell:
        return 0
    return max(0, allotment - _consumption(db, room.customer_hotel_room_id, stay_date))


def available_for_stay(
    db: Session, room: CustomerHotelRoom, check_in: dt.date, check_out: dt.date
) -> int:
    """How many of this room can be booked for the WHOLE stay — the minimum
    availability across its nights (a stay needs the room every night). 0 when the
    stay has no nights."""
    nights = stay_dates(check_in, check_out)
    if not nights:
        return 0
    return min(available_on(db, room, d) for d in nights)


def availability_map(
    db: Session, room: CustomerHotelRoom, check_in: dt.date, check_out: dt.date
) -> dict[str, int]:
    """Per-night availability, for admin/debug views."""
    return {d.isoformat(): available_on(db, room, d) for d in stay_dates(check_in, check_out)}


# ---------------------------------------------------------------------------
# Reservation lifecycle (writes)
# ---------------------------------------------------------------------------
def _ensure_inventory_row(db: Session, room: CustomerHotelRoom, stay_date: dt.date) -> None:
    """Make sure a supply row exists so it can be locked. Seeds the allotment
    from the room's static ``total_inventory``. Race-safe: a concurrent creator
    is tolerated (ON CONFLICT on PostgreSQL; a pre-check elsewhere)."""
    table = CustomerHotelRoomInventory.__table__
    values = {
        "room_id": room.customer_hotel_room_id,
        "stay_date": stay_date,
        "allotment": int(room.total_inventory),
    }
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        db.execute(
            pg_insert(table).values(**values).on_conflict_do_nothing(
                constraint="uq_hotel_room_inventory_room_date"
            )
        )
    else:  # SQLite / others — best effort; a unique violation here is benign.
        exists = db.execute(
            select(CustomerHotelRoomInventory.customer_hotel_room_inventory_id).where(
                CustomerHotelRoomInventory.room_id == room.customer_hotel_room_id,
                CustomerHotelRoomInventory.stay_date == stay_date,
            )
        ).first()
        if exists is None:
            db.add(CustomerHotelRoomInventory(**values))
            db.flush()


def _lock_supply(db: Session, room_id: int, stay_date: dt.date) -> CustomerHotelRoomInventory:
    return db.execute(
        select(CustomerHotelRoomInventory)
        .where(
            CustomerHotelRoomInventory.room_id == room_id,
            CustomerHotelRoomInventory.stay_date == stay_date,
        )
        .with_for_update()
    ).scalar_one()


def reserve_rooms(
    db: Session,
    *,
    hotel_booking_id: int,
    rooms: list[CustomerHotelRoom],
    check_in: dt.date,
    check_out: dt.date,
) -> int:
    """Atomically HOLD every (room-type, night) this stay needs, or raise.

    ``rooms`` is the flat list of room objects booked (repeats allowed, mixed
    types allowed); the per-type count per night is derived here. Returns the
    number of reservation rows written. Must run inside the booking's transaction
    so a failure (raise) rolls the whole thing back.
    """
    nights = stay_dates(check_in, check_out)
    if not nights:
        raise HotelInventoryUnavailable(
            rooms[0].customer_hotel_room_id if rooms else 0, check_in, 1, 0,
            room_name=(rooms[0].name if rooms else None),
        )

    # count per room type, and keep a representative object for name/total_inventory
    by_room: dict[int, int] = {}
    obj: dict[int, CustomerHotelRoom] = {}
    for r in rooms:
        by_room[r.customer_hotel_room_id] = by_room.get(r.customer_hotel_room_id, 0) + 1
        obj[r.customer_hotel_room_id] = r

    # Deterministic lock order (room_id, then date) to avoid deadlocks between
    # two multi-room stays that overlap.
    targets = sorted(
        ((room_id, d) for room_id in by_room for d in nights),
        key=lambda t: (t[0], t[1]),
    )

    written = 0
    now = _now()
    expires = _hold_expiry()
    for room_id, d in targets:
        needed = by_room[room_id]
        room = obj[room_id]
        _ensure_inventory_row(db, room, d)
        supply = _lock_supply(db, room_id, d)  # serialization point
        if supply.stop_sell:
            raise HotelInventoryUnavailable(room_id, d, needed, 0, room_name=room.name)
        consumed = _consumption(db, room_id, d)  # read AFTER the lock
        available = supply.allotment - consumed
        if available < needed:
            raise HotelInventoryUnavailable(room_id, d, needed, max(0, available), room_name=room.name)
        db.add(CustomerHotelBookingReservation(
            hotel_booking_id=hotel_booking_id,
            room_id=room_id,
            stay_date=d,
            quantity=needed,
            status=_HELD,
            expires_at=expires,
            created_at=now,
        ))
        db.flush()
        written += 1
    return written


def confirm_reservations(db: Session, hotel_booking_id: int) -> int:
    """Promote this booking's HELD nights to confirmed — atomically, under a lock,
    and only if the rooms are still ours. Returns how many rows were promoted.

    H2 PHASE 1 SAFETY. A hold that LAPSED before the payment confirmed (a slow,
    async, manual or deferred-sweep confirmation) may have been handed to another
    booking in the meantime. So this does NOT blindly flip ``held`` to
    ``confirmed`` any more. It:

      1. locks THIS booking's held rows (``FOR UPDATE``) so a concurrent expiry
         sweep or cancellation cannot release them underneath us;
      2. locks each night's supply row (``FOR UPDATE``), in deterministic
         (room, date) order, as the serialization point against other reserves;
      3. re-checks every night: if what OTHER bookings actively hold/confirm plus
         this booking's own quantity would exceed the allotment, the stay can no
         longer be honoured — it raises :class:`HotelReservationUnfulfillable`
         and promotes NOTHING (all-or-nothing);
      4. otherwise promotes every held row to ``confirmed`` and clears its expiry.

    IDEMPOTENT. A booking already confirmed (or released) has no ``held`` rows, so
    the call promotes nothing and raises nothing. Because the consumption check
    EXCLUDES this booking, a legitimate re-confirmation never counts against
    itself, and a non-expired hold always passes (it was still counting against
    everyone else) — only a genuinely lost, lapsed hold is ever refused.

    ``SELECT ... FOR UPDATE`` is a no-op on SQLite, so the unit suite proves the
    all-or-nothing logic and the PostgreSQL suite proves the lock.
    """
    held = db.execute(
        select(CustomerHotelBookingReservation)
        .where(
            CustomerHotelBookingReservation.hotel_booking_id == hotel_booking_id,
            CustomerHotelBookingReservation.status == _HELD,
        )
        .with_for_update()
    ).scalars().all()
    if not held:
        return 0

    needed: dict[tuple[int, dt.date], int] = {}
    for r in held:
        needed[(r.room_id, r.stay_date)] = needed.get((r.room_id, r.stay_date), 0) + int(r.quantity)

    for room_id, d in sorted(needed, key=lambda t: (t[0], t[1])):
        supply = _lock_supply(db, room_id, d)                      # serialization point
        taken_by_others = _consumption(db, room_id, d, exclude_booking_id=hotel_booking_id)
        if taken_by_others + needed[(room_id, d)] > supply.allotment:
            raise HotelReservationUnfulfillable(
                hotel_booking_id, room_id, d, needed[(room_id, d)],
                max(0, supply.allotment - taken_by_others),
            )

    now = _now()
    for r in held:
        r.status = _CONFIRMED
        r.expires_at = None
        r.updated_at = now
    db.flush()
    return len(held)


def release_reservations(db: Session, hotel_booking_id: int) -> int:
    """Free this booking's nights (held/confirmed → released). EXACTLY ONCE: a
    repeated cancellation matches no active row and frees nothing a second time.
    Returns how many rows were released."""
    result = db.execute(
        update(CustomerHotelBookingReservation)
        .where(
            CustomerHotelBookingReservation.hotel_booking_id == hotel_booking_id,
            CustomerHotelBookingReservation.status.in_((_HELD, _CONFIRMED)),
        )
        .values(status=_RELEASED, expires_at=None)
    )
    return int(result.rowcount or 0)


def reclaim_expired(db: Session, *, before: dt.datetime | None = None) -> int:
    """Housekeeping: flip lapsed holds to released so the ledger stays tidy.

    Not required for correctness — availability already excludes an expired hold —
    but it keeps the active set small. Safe to run any time. Returns the count."""
    cutoff = before or _now()
    result = db.execute(
        update(CustomerHotelBookingReservation)
        .where(
            CustomerHotelBookingReservation.status == _HELD,
            CustomerHotelBookingReservation.expires_at <= cutoff,
        )
        .values(status=_RELEASED)
    )
    return int(result.rowcount or 0)


# ---------------------------------------------------------------------------
# Admin supply management
# ---------------------------------------------------------------------------
def set_allotment(
    db: Session, room: CustomerHotelRoom, stay_date: dt.date, allotment: int,
) -> CustomerHotelRoomInventory:
    """Create or update the supply row for one (room, night)."""
    if allotment < 0:
        raise ValueError("allotment cannot be negative")
    row = _lock_supply_or_none(db, room.customer_hotel_room_id, stay_date)
    if row is None:
        row = CustomerHotelRoomInventory(
            room_id=room.customer_hotel_room_id, stay_date=stay_date, allotment=allotment,
        )
        db.add(row)
    else:
        row.allotment = allotment
    db.flush()
    return row


def set_stop_sell(
    db: Session, room: CustomerHotelRoom, stay_date: dt.date, stop_sell: bool,
) -> CustomerHotelRoomInventory:
    """Close or reopen a (room, night). Seeds the allotment from the room's
    static stock if the row does not exist yet."""
    row = _lock_supply_or_none(db, room.customer_hotel_room_id, stay_date)
    if row is None:
        row = CustomerHotelRoomInventory(
            room_id=room.customer_hotel_room_id, stay_date=stay_date,
            allotment=int(room.total_inventory), stop_sell=stop_sell,
        )
        db.add(row)
    else:
        row.stop_sell = stop_sell
    db.flush()
    return row


def _lock_supply_or_none(db: Session, room_id: int, stay_date: dt.date):
    return db.execute(
        select(CustomerHotelRoomInventory).where(
            CustomerHotelRoomInventory.room_id == room_id,
            CustomerHotelRoomInventory.stay_date == stay_date,
        )
    ).scalar_one_or_none()


def calendar(
    db: Session, room: CustomerHotelRoom, start: dt.date, end: dt.date,
) -> list[dict]:
    """Per-night supply/consumption for an admin calendar, start..end inclusive.

    One entry per night with ``allotment`` (effective), ``booked`` (active
    consumption), ``available`` and ``stop_sell``.
    """
    out: list[dict] = []
    d = start
    while d <= end:
        allotment, stop_sell = _allotment_for(db, room, d)
        booked = _consumption(db, room.customer_hotel_room_id, d)
        out.append({
            "date": d.isoformat(),
            "allotment": allotment,
            "booked": booked,
            "available": 0 if stop_sell else max(0, allotment - booked),
            "stop_sell": stop_sell,
        })
        d += dt.timedelta(days=1)
    return out
