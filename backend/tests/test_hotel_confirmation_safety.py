"""Confirmation-path safety for hotel bookings (H2 Phase 1 correction).

Exercises the REAL payment-confirmation entry point
``payment_verification_hotel_service.confirm_booking`` against the throw-away
SQLite catalogue built by ``tests.test_hotel_booking_service`` (its ``env``
fixture and builders). confirm_booking is the single function every confirmation
path funnels through — the customer redirect, the webhook, the admin/manual
screen and the deferred sweep all call ``verify_and_capture`` -> this — so proving
it here proves the rule for all of them.

What is pinned:
  * a valid captured payment confirms the booking and promotes its held nights;
  * a captured payment for a booking whose held room was lost (expired hold taken
    by another booking) is NOT confirmed — the booking is voided and routed to the
    maker-checker refund desk, the capture record is preserved, and no refund is
    issued automatically;
  * a duplicate confirmation is idempotent (no second confirm, no double count,
    no second refund/cancellation request).
"""
from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select

from app.models_customer import (
    CustomerBookingStatus,
    CustomerCancellationRequest,
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerHotelBookingReservation,
    CustomerPaymentStatus,
    CustomerRefundAttempt,
)
from app.services import customer_hotel_booking_service as bookings
from app.services import customer_hotel_inventory_service as inventory
from app.services import payment_verification_hotel_service as verify_hotel

# Reuse the hotel harness (fixture + builders).
from tests.test_hotel_booking_service import (  # noqa: F401  (env is a fixture)
    TOMORROW,
    _customer,
    _guest,
    _hotel,
    _id,
    _stay,
    env,
)

ONE_NIGHT = dict(check_in=TOMORROW, check_out=TOMORROW + dt.timedelta(days=1))


def _room(db, rid):
    from app.models_customer import CustomerHotelRoom
    return db.get(CustomerHotelRoom, rid)


def _confirmed(db, rid, on):
    return db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.room_id == rid,
        CustomerHotelBookingReservation.stay_date == on,
        CustomerHotelBookingReservation.status == "confirmed")).scalars().all()


def _captured_payment(db, booking, *, pid):
    p = CustomerHotelBookingPayment(
        hotel_booking_id=booking.customer_hotel_booking_id, method="gateway",
        status=CustomerPaymentStatus.CAPTURED.value, amount=booking.total_amount,
        currency=booking.currency, provider="razorpay",
        provider_payment_id=pid, provider_order_id="ord_" + pid,
    )
    db.add(p)
    db.flush()
    return p


def test_valid_captured_payment_confirms_and_promotes(env):
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 2, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    b = bookings.create_booking(db, c, {"stay": _stay(hid, rid, **ONE_NIGHT), "guests": [_guest()]})
    db.commit()
    p = _captured_payment(db, b, pid="pay_ok")
    assert verify_hotel.confirm_booking(db, p, b) is True
    db.commit()
    got = db.get(CustomerHotelBooking, b.customer_hotel_booking_id)
    assert got.status == CustomerBookingStatus.CONFIRMED.value
    rows = _confirmed(db, rid, TOMORROW)
    assert len(rows) == 1 and rows[0].expires_at is None
    db.close()


def test_captured_but_unfulfillable_is_voided_and_routed_to_refund_review(env):
    """A's hold lapses, B takes and confirms the room, then A's late payment is
    captured. confirm_booking must NOT confirm A: it voids the booking, preserves
    the captured payment, opens exactly one maker-checker refund request, issues
    no refund, and leaves B as the only confirmed holder (no oversell)."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    a = bookings.create_booking(db, c, {"stay": _stay(hid, rid, **ONE_NIGHT), "guests": [_guest()]})
    db.commit()
    arow = db.execute(select(CustomerHotelBookingReservation).where(
        CustomerHotelBookingReservation.hotel_booking_id == a.customer_hotel_booking_id)).scalar_one()
    arow.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
    db.commit()
    # B takes the freed room and is confirmed.
    b = bookings.create_booking(db, c, {"stay": _stay(hid, rid, **ONE_NIGHT), "guests": [_guest()]})
    inventory.confirm_reservations(db, b.customer_hotel_booking_id)
    db.commit()
    # A's late captured payment.
    pa = _captured_payment(db, a, pid="pay_a")
    assert verify_hotel.confirm_booking(db, pa, a) is False      # NOT confirmed
    db.commit()

    got = db.get(CustomerHotelBooking, a.customer_hotel_booking_id)
    assert got.status == CustomerBookingStatus.CANCELLED.value   # voided, not confirmed
    assert pa.status == CustomerPaymentStatus.CAPTURED.value     # capture record preserved
    reqs = db.execute(select(CustomerCancellationRequest).where(
        CustomerCancellationRequest.booking_ref == a.booking_ref)).scalars().all()
    assert len(reqs) == 1                                        # one refund-review request
    assert reqs[0].product == "hotel" and reqs[0].status == "requested"
    assert db.execute(select(CustomerRefundAttempt)).scalars().all() == []   # NO auto-refund
    # A's nights were released; B is the only confirmed holder — never oversold.
    assert len(_confirmed(db, rid, TOMORROW)) == 1
    db.close()


def test_duplicate_confirmation_is_idempotent(env):
    """A re-delivered webhook / repeated confirmation confirms once: the second
    call is a no-op, with no second notification, no double-counted night and no
    spurious refund request."""
    c = _customer(env)
    hid, (rid,) = _hotel(env, rooms=[{"id": _id(), "price": 1000, "inventory": 1, "name": "Deluxe"}])
    db = env.db()
    room = _room(db, rid)
    b = bookings.create_booking(db, c, {"stay": _stay(hid, rid, **ONE_NIGHT), "guests": [_guest()]})
    db.commit()
    p = _captured_payment(db, b, pid="pay_dup")
    assert verify_hotel.confirm_booking(db, p, b) is True
    db.commit()
    assert verify_hotel.confirm_booking(db, p, b) is False       # idempotent no-op
    db.commit()
    got = db.get(CustomerHotelBooking, b.customer_hotel_booking_id)
    assert got.status == CustomerBookingStatus.CONFIRMED.value
    assert len(_confirmed(db, rid, TOMORROW)) == 1               # not doubled
    assert inventory.available_on(db, room, TOMORROW) == 0
    # A confirmed (fulfilled) booking opens NO refund request.
    assert db.execute(select(CustomerCancellationRequest).where(
        CustomerCancellationRequest.booking_ref == b.booking_ref)).scalars().all() == []
    db.close()
