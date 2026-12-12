"""The B2C flight-reschedule request lifecycle — Phase 3B.

Mirrors ``customer_cancellation_admin_service`` one desk over: a customer raises
a request (``create_request``), the desk decides it (``decide`` → approve/reject),
and approving APPLIES the date change to the booking in demo mode. The original
itinerary is snapshotted onto the request row at creation, so the booking keeps a
history of the change. No live supplier call and no money movement happen here.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerBooking,
    CustomerBookingSegment,
    CustomerRescheduleRequest,
)
from app.services import flight_reschedule_policy as policy

SEQUENCE = "seq_customer_reschedule_number"
OPEN_STATUSES = ("requested", "approved")


class RescheduleError(ValueError):
    """A reschedule request that cannot proceed; carries a customer-safe message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def next_reference(db: Session) -> str:
    """``RSH-20261127-000001`` — date-stamped and sequence-backed on Postgres;
    a count-based fallback on SQLite (tests), which has no sequences."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        number = db.scalar(select(func.nextval(SEQUENCE)))
    else:
        number = (db.scalar(select(func.count()).select_from(CustomerRescheduleRequest)) or 0) + 1
    return f"RSH-{_now():%Y%m%d}-{int(number):06d}"


def flight_booking(db: Session, booking_ref: str) -> CustomerBooking | None:
    return db.scalar(select(CustomerBooking).where(CustomerBooking.booking_ref == booking_ref))


def open_request_for(db: Session, booking_ref: str) -> CustomerRescheduleRequest | None:
    return db.scalar(
        select(CustomerRescheduleRequest)
        .where(
            CustomerRescheduleRequest.booking_ref == booking_ref,
            CustomerRescheduleRequest.status.in_(OPEN_STATUSES),
        )
        .limit(1)
    )


def create_request(
    db: Session, customer, booking: CustomerBooking, new_flight_number: str,
    new_travel_date: dt.date, reason: str | None,
) -> CustomerRescheduleRequest:
    """Validate the chosen alternative (server-priced) and open a desk request.
    Does NOT change the booking — an admin approves first."""
    if booking is None:
        raise RescheduleError("not_found", "No such booking on your account.")
    if open_request_for(db, booking.booking_ref) is not None:
        raise RescheduleError("duplicate", "A reschedule request is already open for this booking.")
    try:
        q = policy.quote(booking, new_flight_number, new_travel_date)
    except ValueError as exc:
        raise RescheduleError("invalid", str(exc)) from exc

    req = CustomerRescheduleRequest(
        reschedule_ref=next_reference(db),
        customer_id=customer.customer_id,
        product="flight",
        booking_ref=booking.booking_ref,
        reason=reason,
        status="requested",
        original_flight_number=booking.flight_number,
        original_travel_date=booking.travel_date,
        original_departure=booking.departure_time,
        original_arrival=booking.arrival_time,
        original_base_fare=booking.base_fare,
        new_flight_number=q["flight_number"],
        new_travel_date=new_travel_date,
        new_departure=q["departure"],
        new_arrival=q["arrival"],
        new_duration_label=q["duration_label"],
        new_base_fare=Decimal(str(q["base_fare"])),
        fare_difference=Decimal(str(q["fare_difference"])),
        change_fee=Decimal(str(q["change_fee"])),
        amount_payable=Decimal(str(q["amount_payable"])),
    )
    db.add(req)
    db.flush()
    return req


def list_for_customer(db: Session, customer) -> list[CustomerRescheduleRequest]:
    return list(db.scalars(
        select(CustomerRescheduleRequest)
        .where(CustomerRescheduleRequest.customer_id == customer.customer_id)
        .order_by(CustomerRescheduleRequest.created_at.desc())
    ).all())


def get(db: Session, reschedule_ref: str) -> CustomerRescheduleRequest | None:
    return db.scalar(
        select(CustomerRescheduleRequest).where(CustomerRescheduleRequest.reschedule_ref == reschedule_ref)
    )


def _apply_to_booking(db: Session, req: CustomerRescheduleRequest) -> None:
    """Move the booking onto the new flight: itinerary + the base/taxes fare
    (other components — seats, meals, baggage — carry over), and the primary
    segment with it. Demo mode: no payment of the difference is collected."""
    booking = flight_booking(db, req.booking_ref)
    if booking is None:
        return
    on_board, minutes = policy.board.lookup(req.new_flight_number)
    base, taxes = policy.pricing.flight_fare(req.new_flight_number, minutes)
    # Store the spaced display form ("QP 1405"), matching how the booking flow
    # wrote the original, so My Trips and the e-ticket read it unchanged.
    booking.flight_number = policy.flight_label(req.new_flight_number)
    booking.airline = policy.airline_of(req.new_flight_number) or booking.airline
    booking.travel_date = req.new_travel_date
    booking.departure_time = req.new_departure
    booking.arrival_time = req.new_arrival
    booking.duration_label = req.new_duration_label
    booking.base_fare = base
    booking.taxes = taxes
    booking.total_amount = (
        Decimal(str(base)) + Decimal(str(taxes))
        + Decimal(str(booking.seat_charges or 0)) + Decimal(str(booking.baggage_total or 0))
        + Decimal(str(booking.meal_total or 0)) + Decimal(str(booking.service_total or 0))
        - Decimal(str(booking.discount or 0))
    )
    booking.updated_at = _now()

    seg = db.scalar(
        select(CustomerBookingSegment)
        .where(CustomerBookingSegment.customer_booking_id == booking.customer_booking_id)
        .order_by(CustomerBookingSegment.segment_index.asc())
        .limit(1)
    )
    if seg is not None:
        seg.flight_number = policy.flight_label(req.new_flight_number)
        seg.airline = booking.airline
        seg.travel_date = req.new_travel_date
        seg.departure_time = req.new_departure
        seg.arrival_time = req.new_arrival
        seg.duration_label = req.new_duration_label
        seg.base_fare = base
        seg.taxes = taxes


def decide(db: Session, req: CustomerRescheduleRequest, action: str, admin_notes: str | None) -> CustomerRescheduleRequest:
    """Approve (apply the change) or reject a request. Legal only from
    ``requested``. The caller records the actor in the activity log."""
    if req.status != "requested":
        raise RescheduleError("terminal", f"This request is already {req.status}.")
    if action == "approve":
        _apply_to_booking(db, req)
        req.status = "approved"
    elif action == "reject":
        req.status = "rejected"
    else:
        raise RescheduleError("invalid", "Unknown action.")
    if admin_notes:
        req.admin_notes = admin_notes
    req.updated_at = _now()
    db.flush()
    return req
