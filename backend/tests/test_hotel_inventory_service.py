"""Date-based hotel inventory + reservation unit tests (H2 Phase 1).

Runs against the throw-away SQLite catalogue built by
``tests.test_hotel_booking_service`` (its ``env`` fixture and builders are reused
so the two suites share one source of truth for hotels/rooms). SQLite proves the
LOGIC — availability maths, lifecycle, idempotent release, expiry, stop-sell,
overrides, multi-room all-or-nothing. The row LOCK that makes concurrent reserves
safe is a no-op on SQLite and is proved separately against real PostgreSQL in
``test_hotel_inventory_postgres.py``.
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select

from app.models_customer import (
    CustomerHotelBookingReservation,
    CustomerHotelRoom,
    CustomerHotelRoomInventory,
)
from app.services import customer_hotel_booking_service as bookings
from app.services import customer_hotel_inventory_service as inventory

# Reuse the hotel test harness (fixture + builders).
from tests.test_hotel_booking_service import (  # noqa: F401  (env is a fixture)
    LATER,
    TOMORROW,
    _customer,
    _hotel,
    _guest,
    _id,
    _stay,
    env,
)

D1 = TOMORROW                       # one-night stay helper: D1 -> D1+1
D1_OUT = TOMORROW + dt.timedelta(days=1)


def _room(db, rid) -> CustomerHotelRoom:
    return db.get(CustomerHotelRoom, rid)


def _reserve(db, booking_id, room, check_in, check_out, n=1):
    """Reserve ``n`` of one room for a stay (builds the flat rooms list)."""
    return inventory.reserve_rooms(
        db, hotel_booking_id=booking_id, rooms=[room] * n,
        check_in=check_in, check_out=check_out,
    )


# --------------------------------------------------------------- availability
def test_available_defaults_to_static_total_inventory(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 4, "name": "Deluxe"}])
    db = env.db()
    assert inventory.available_for_stay(db, _room(db, rid), D1, D1_OUT) == 4
    db.close()


def test_single_and_multi_night_consume_each_night(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 3, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    # 3-night stay consumes all three nights.
    _reserve(db, 9001, room, D1, D1 + dt.timedelta(days=3), n=1)
    db.commit()
    assert inventory.available_for_stay(db, room, D1, D1 + dt.timedelta(days=3)) == 2
    # a later, non-overlapping night is untouched
    assert inventory.available_for_stay(db, room, D1 + dt.timedelta(days=5),
                                        D1 + dt.timedelta(days=6)) == 3
    db.close()


def test_checkout_is_exclusive(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    # Book 10->13: consumes 10, 11, 12.
    base = dt.date(2027, 6, 10)
    _reserve(db, 9101, room, base, base + dt.timedelta(days=3), n=1)
    db.commit()
    assert inventory.available_on(db, room, base) == 0
    assert inventory.available_on(db, room, base + dt.timedelta(days=2)) == 0   # the 12th
    assert inventory.available_on(db, room, base + dt.timedelta(days=3)) == 1   # the 13th is free
    db.close()


def test_zero_inventory_is_unavailable(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 0, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    assert inventory.available_for_stay(db, room, D1, D1_OUT) == 0
    with pytest.raises(inventory.HotelInventoryUnavailable):
        _reserve(db, 9201, room, D1, D1_OUT, n=1)
    db.close()


def test_partial_availability_blocks_the_whole_stay(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    # Fill ONLY the middle night of a 3-night stay.
    mid = D1 + dt.timedelta(days=1)
    _reserve(db, 9301, room, mid, mid + dt.timedelta(days=1), n=1)
    db.commit()
    # The whole 3-night stay is now unavailable (min across nights is 0).
    assert inventory.available_for_stay(db, room, D1, D1 + dt.timedelta(days=3)) == 0
    with pytest.raises(inventory.HotelInventoryUnavailable):
        _reserve(db, 9302, room, D1, D1 + dt.timedelta(days=3), n=1)
    db.close()


# --------------------------------------------------------------- multi-room
def test_multiple_rooms_same_type(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 3, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 9401, room, D1, D1_OUT, n=2)   # two of the type, one night
    db.commit()
    assert inventory.available_on(db, room, D1) == 1
    row = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 9401)).scalar_one()
    assert row.quantity == 2   # one row, quantity 2 — not two rows
    db.close()


def test_multi_room_type_all_or_nothing(env):
    i1, i2 = _id(), _id()
    hid, (deluxe, premium) = _hotel(env, rooms=[
        {"id": i1, "price": 1000, "inventory": 3, "name": "Deluxe"},
        {"id": i2, "price": 2000, "inventory": 0, "name": "Premium"},   # sold out
    ])
    db = env.db()
    dl, pm = _room(db, deluxe), _room(db, premium)
    # One booking wanting a Deluxe AND a Premium must fail as a whole.
    with pytest.raises(inventory.HotelInventoryUnavailable):
        inventory.reserve_rooms(db, hotel_booking_id=9501, rooms=[dl, pm],
                                check_in=D1, check_out=D1_OUT)
    db.rollback()   # the caller (router) rolls the transaction back on failure
    # Neither room was left consumed.
    assert inventory.available_on(db, dl, D1) == 3
    assert inventory.available_on(db, pm, D1) == 0
    db.close()


# --------------------------------------------------------------- stop-sell / overrides
def test_stop_sell_closes_the_date(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    inventory.set_stop_sell(db, room, D1, True)
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    with pytest.raises(inventory.HotelInventoryUnavailable):
        _reserve(db, 9601, room, D1, D1_OUT, n=1)
    # Reopen.
    inventory.set_stop_sell(db, room, D1, False)
    db.commit()
    assert inventory.available_on(db, room, D1) == 5
    db.close()


def test_date_override_changes_allotment(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    inventory.set_allotment(db, room, D1, 2)   # override 5 -> 2 for that night
    db.commit()
    assert inventory.available_on(db, room, D1) == 2
    _reserve(db, 9701, room, D1, D1_OUT, n=2)
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    with pytest.raises(inventory.HotelInventoryUnavailable):
        _reserve(db, 9702, room, D1, D1_OUT, n=1)
    db.close()


# --------------------------------------------------------------- lifecycle
def test_expired_hold_frees_the_night(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 9801, room, D1, D1_OUT, n=1)
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    # Force the hold to have lapsed.
    row = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 9801)).scalar_one()
    row.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    # An expired HELD row no longer counts — the night is bookable again.
    assert inventory.available_on(db, room, D1) == 1
    assert _reserve(db, 9802, room, D1, D1_OUT, n=1) == 1
    db.commit()
    # Housekeeping flips the lapsed hold to released.
    assert inventory.reclaim_expired(db) >= 1
    db.close()


def test_confirm_makes_hold_permanent(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 9901, room, D1, D1_OUT, n=1)
    inventory.confirm_reservations(db, 9901)
    db.commit()
    row = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 9901)).scalar_one()
    assert row.status == "confirmed" and row.expires_at is None
    # Even with a past "expiry", a confirmed row keeps consuming.
    assert inventory.available_on(db, room, D1) == 0
    db.close()


def test_cancellation_restores_inventory_exactly_once(env):
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 10001, room, D1, D1_OUT, n=1)
    inventory.confirm_reservations(db, 10001)
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    # First cancel frees the night.
    assert inventory.release_reservations(db, 10001) == 1
    db.commit()
    assert inventory.available_on(db, room, D1) == 1
    # Second cancel frees nothing more — no double restore.
    assert inventory.release_reservations(db, 10001) == 0
    db.commit()
    assert inventory.available_on(db, room, D1) == 1
    db.close()


# --------------------------------------------------------------- booking integration
def test_create_booking_holds_inventory(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    # The last room is now gone for those dates; a second booking is refused.
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.rollback()
    db.close()


def test_idempotent_booking_reserves_once(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 5, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    # A one-night stay so the booking has exactly one reservation row.
    stay = _stay(hid, rid, check_in=TOMORROW, check_out=TOMORROW + dt.timedelta(days=1))
    payload = {"stay": stay, "guests": [_guest()], "idempotency_key": "same-key-1"}
    b1 = bookings.create_booking(db, c, payload)
    db.commit()
    b2 = bookings.create_booking(db, c, payload)
    db.commit()
    assert b1.customer_hotel_booking_id == b2.customer_hotel_booking_id
    # Exactly one reservation row for the (booking, room, night) — not doubled by
    # the second (idempotent) call.
    rows = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == b1.customer_hotel_booking_id)).scalars().all()
    assert len(rows) == 1 and rows[0].quantity == 1
    # Consumed exactly one of the five.
    assert inventory.available_on(db, room, TOMORROW) == 4
    db.close()


def test_cancel_booking_restores_inventory(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    b = bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    assert inventory.available_on(db, room, TOMORROW) == 0
    bookings.cancel(db, b)
    db.commit()
    assert inventory.available_on(db, room, TOMORROW) == 1
    db.close()


def test_sequential_overbooking_is_refused(env):
    """The last room: two bookings in a row — the second is refused (the logic
    half of the concurrency guarantee; the lock half is the PostgreSQL suite)."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.commit()
    with pytest.raises(bookings.HotelBookingError):
        bookings.create_booking(db, c, {"stay": _stay(hid, rid), "guests": [_guest()]})
    db.rollback()
    # Still exactly one active reservation for that night across all bookings.
    room = _room(db, rid)
    assert inventory.available_on(db, room, TOMORROW) == 0
    db.close()


# ======================================================= reservation lifecycle
# The six questions H2 Phase 1 must answer explicitly (see docs / final report).
# These exercise the REAL services and the reservation ledger — no mocks, no
# bypassed checks.

def _confirmed_rows(db, rid, on):
    return db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.room_id == rid,
        CustomerHotelBookingReservation.stay_date == on,
        CustomerHotelBookingReservation.status == "confirmed")).scalars().all()


def test_failed_or_absent_payment_leaves_hold_unconfirmed_and_it_lapses(env):
    """Q1 (payment fails) + Q2 (booking stays pending). ``create_booking`` HOLDS
    the night; a failed/never-arriving payment never calls
    ``confirm_reservations``, so the row stays ``held`` with its ``expires_at``
    and keeps blocking — until the hold lapses, when the night frees itself. An
    unpaid or abandoned booking therefore never permanently consumes stock, and
    nothing has to actively cancel it for availability to be right."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    b = bookings.create_booking(
        db, c, {"stay": _stay(hid, rid, check_in=TOMORROW, check_out=D1_OUT), "guests": [_guest()]})
    db.commit()
    rows = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == b.customer_hotel_booking_id)).scalars().all()
    assert rows and all(r.status == "held" and r.expires_at is not None for r in rows)
    # Pending booking still blocks the night.
    assert inventory.available_on(db, room, TOMORROW) == 0
    # Payment failed / never came -> confirm_reservations was never called -> the
    # hold lapses and the night is bookable again.
    for r in rows:
        r.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    assert inventory.available_on(db, room, TOMORROW) == 1
    # And it was never promoted behind our backs.
    assert _confirmed_rows(db, rid, TOMORROW) == []
    db.close()


def test_expired_hold_cannot_be_confirmed_once_another_booking_took_it(env):
    """Q4 FIXED. An expired hold that another booking has since taken can no
    longer be confirmed: confirm_reservations locks the night, sees the room gone
    and raises HotelReservationUnfulfillable, promoting NOTHING. The room is never
    oversold — only the booking that actually holds it stays confirmed."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 11001, room, D1, D1_OUT, n=1)
    db.commit()
    a = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 11001)).scalar_one()
    a.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    assert inventory.available_on(db, room, D1) == 1   # A no longer counts
    # B takes the freed room and confirms it.
    _reserve(db, 11002, room, D1, D1_OUT, n=1)
    inventory.confirm_reservations(db, 11002)
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    # A's LATE confirmation of its EXPIRED, now-lost hold is refused; nothing promoted.
    with pytest.raises(inventory.HotelReservationUnfulfillable):
        inventory.confirm_reservations(db, 11001)
    db.rollback()
    # Exactly one confirmed row survives (B's) — never an oversell.
    assert len(_confirmed_rows(db, rid, D1)) == 1
    assert inventory.available_on(db, room, D1) == 0
    db.close()


def test_valid_unexpired_hold_confirms_successfully(env):
    """A normal, unexpired hold confirms and becomes permanent (expiry cleared);
    its room stays consumed."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 2, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 13001, room, D1, D1_OUT, n=1)
    assert inventory.confirm_reservations(db, 13001) == 1
    db.commit()
    rows = _confirmed_rows(db, rid, D1)
    assert len(rows) == 1 and rows[0].expires_at is None
    assert inventory.available_on(db, room, D1) == 1
    db.close()


def test_released_inventory_can_be_reacquired_and_confirmed(env):
    """After a hold lapses and frees the night, another booking acquires that
    inventory and confirms it normally — the freed room really is sellable."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 13101, room, D1, D1_OUT, n=1)
    db.commit()
    a = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 13101)).scalar_one()
    a.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    assert _reserve(db, 13102, room, D1, D1_OUT, n=1) == 1
    assert inventory.confirm_reservations(db, 13102) == 1
    db.commit()
    assert inventory.available_on(db, room, D1) == 0
    assert len(_confirmed_rows(db, rid, D1)) == 1
    db.close()


def test_reconfirm_is_idempotent_and_never_double_counts(env):
    """Confirming the same booking twice promotes once; the second call is a
    no-op and cannot push consumption past the allotment."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 13201, room, D1, D1_OUT, n=1)
    assert inventory.confirm_reservations(db, 13201) == 1
    db.commit()
    assert inventory.confirm_reservations(db, 13201) == 0   # idempotent no-op
    db.commit()
    assert len(_confirmed_rows(db, rid, D1)) == 1
    assert inventory.available_on(db, room, D1) == 0
    db.close()


def test_cancellation_then_expiry_sweep_frees_exactly_once(env):
    """Q5 (cancel vs expiry race) + Q6 (no double release). A held row that has
    lapsed is cancelled first; the expiry sweep then finds nothing to reclaim. The
    night is freed exactly once and never counts negative."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 12001, room, D1, D1_OUT, n=1)
    db.commit()
    r = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 12001)).scalar_one()
    r.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    assert inventory.release_reservations(db, 12001) == 1   # cancel frees it
    db.commit()
    assert inventory.reclaim_expired(db) == 0               # sweep finds nothing left
    db.commit()
    assert inventory.available_on(db, room, D1) == 1
    db.close()


def test_expiry_sweep_then_cancellation_frees_exactly_once(env):
    """Q5/Q6, the opposite order. The sweep reclaims the lapsed hold first; a
    later cancellation matches no active row and frees nothing more — the two
    paths cannot double-release."""
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    _reserve(db, 12101, room, D1, D1_OUT, n=1)
    db.commit()
    r = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == 12101)).scalar_one()
    r.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    assert inventory.reclaim_expired(db) == 1               # sweep first
    db.commit()
    assert inventory.release_reservations(db, 12101) == 0   # cancel finds nothing active
    db.commit()
    assert inventory.available_on(db, room, D1) == 1
    db.close()
