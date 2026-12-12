"""Cab Booking admin, Stage 3: the booking desk, assignment, trip statuses,
admin cancellation, refund hand-off and the cab dashboard.

REUSES, NEVER DUPLICATES
* Confirmation: only ``payment_verification_cab_service.confirm_booking`` (the
  same single writer of CONFIRMED the webhook uses) — it needs a captured payment
  equal to the booking total.
* Refunds: a cancellation with money owed becomes a row on the SHARED
  ``customer_cancellation_requests`` desk. The refund itself is then made only by
  ``customer_refund_service`` from ``/api/admin/cancellations`` — maker-checker,
  provider verification and idempotency included. Nothing here moves money.
* Notifications: ``customer_account_service.notify`` (in-app; idempotent per event).

ASSIGNMENT SAFETY
A driver or vehicle may not be on two live trips whose windows overlap. A trip's
window is pickup -> estimated end (rental hours; end of the return day for a round
trip; the route's duration otherwise) plus a turnaround buffer. The check runs
with the booking, vehicle and driver rows locked ``FOR UPDATE`` in that order, so
two admins assigning the same driver at once serialise: the second sees the
first's assignment and is refused.

Nothing here commits; the router commits with the audit rows.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerCabBooking,
    CustomerCabBookingEvent,
    CustomerCabBookingPayment,
    CustomerCabDriver,
    CustomerCabModel,
    CustomerCabRentalPackage,
    CustomerCabSupplier,
    CustomerCabVehicle,
    CustomerCancellationRequest,
    CustomerPaymentStatus,
    CustomerRefundAttempt,
)
from app.services import cab_supplier_service
from app.services import customer_audit_service
from app.services import customer_cab_booking_service as cab_bookings
from app.services import customer_cab_fleet_admin_service as fleet
from app.services import customer_cab_pricing_service as pricing
from app.services.customer_cab_fleet_admin_service import ACTIVE_TRIP, CabAdminError

IST = pricing.IST
PRODUCT = "cab"
#: Statuses an admin may cancel from. A trip under way is ended, not cancelled.
ADMIN_CANCELLABLE = ("pending", "confirmed", "driver_assigned")
#: Time after a trip's estimated end before the same car/driver can start another.
TURNAROUND = dt.timedelta(minutes=60)
#: How early before pickup a trip may be marked started.
START_EARLY = dt.timedelta(hours=2)
_OPEN_REQUEST = ("requested", "approved", "refund_processing")
_CAPTURED = CustomerPaymentStatus.CAPTURED.value
_REFUNDED = CustomerPaymentStatus.REFUNDED.value


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


_aware = cab_bookings._aware
_num = fleet._num


# ===========================================================================
# Lookups shared with the generic admin services (find_booking & co.)
# ===========================================================================
def booking_by_ref(db: Session, booking_ref: str | None) -> CustomerCabBooking | None:
    ref = (booking_ref or "").strip().upper()
    if not ref:
        return None
    return db.scalar(select(CustomerCabBooking).where(CustomerCabBooking.booking_ref == ref))


def payment_rows(db: Session, booking: CustomerCabBooking) -> list[CustomerCabBookingPayment]:
    return list(db.scalars(
        select(CustomerCabBookingPayment)
        .where(CustomerCabBookingPayment.cab_booking_id == booking.customer_cab_booking_id)
        .order_by(CustomerCabBookingPayment.created_at.desc(),
                  CustomerCabBookingPayment.customer_cab_booking_payment_id.desc())
    ).all())


def destination(booking: CustomerCabBooking) -> str:
    if booking.drop_name:
        return f"{booking.pickup_name} → {booking.drop_name}"
    return f"{booking.pickup_name} (local rental)"


def _lock_booking(db: Session, booking_ref: str) -> CustomerCabBooking:
    ref = (booking_ref or "").strip().upper()
    row = db.execute(
        select(CustomerCabBooking).where(CustomerCabBooking.booking_ref == ref)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if row is None:
        raise CabAdminError("not_found", "No such cab booking.", 404)
    return row


def _event(db: Session, booking: CustomerCabBooking, event_type: str, *, actor=None, actor_name: str | None = None,
           from_status: str | None = None, to_status: str | None = None, note: str | None = None,
           visible: bool = True, actor_type: str = "admin") -> CustomerCabBookingEvent:
    row = CustomerCabBookingEvent(
        cab_booking_id=booking.customer_cab_booking_id, event_type=event_type,
        from_status=from_status, to_status=to_status, note=(note or None) and note[:2000],
        actor_type=actor_type, actor_user_id=getattr(actor, "user_id", None),
        actor_name=(actor_name or getattr(actor, "full_name", None) or None),
        visible_to_customer=visible,
    )
    db.add(row)
    return row


def _notify(db: Session, booking: CustomerCabBooking, kind: str, title: str, message: str) -> None:
    from app.services import customer_account_service as acct  # noqa: PLC0415 - import cycle

    acct.notify(db, booking.customer_id, kind, title=title, message=message, related_ref=booking.booking_ref)


# ===========================================================================
# Trip windows and assignment eligibility
# ===========================================================================
def _rental_hours(db: Session, code: str | None) -> int:
    if code:
        pkg = db.scalar(select(CustomerCabRentalPackage).where(CustomerCabRentalPackage.code == code))
        if pkg is not None:
            return int(pkg.hours)
        m = re.match(r"(\d{1,2})h", code)
        if m:
            return int(m.group(1))
    return 8


def trip_window(db: Session, b: CustomerCabBooking) -> tuple[dt.datetime, dt.datetime]:
    """(start, end incl. turnaround) of the time a booking holds its car and driver."""
    start = _aware(b.pickup_at)
    travel = dt.timedelta(minutes=int(b.duration_min or 120))
    if b.trip_type == "rental":
        end = start + dt.timedelta(hours=_rental_hours(db, b.rental_package_code))
    elif b.trip_type == "round" and b.return_date is not None:
        day_after = dt.datetime.combine(b.return_date + dt.timedelta(days=1), dt.time(0, 0), tzinfo=IST)
        end = max(day_after.astimezone(dt.timezone.utc), start + travel)
    else:
        end = start + travel
    return start, end + TURNAROUND


def _conflicts(db: Session, booking: CustomerCabBooking, *, driver_id: int | None = None,
               vehicle_id: int | None = None) -> list[str]:
    """Live bookings that would overlap ``booking`` on this driver or vehicle."""
    if driver_id is None and vehicle_id is None:
        return []
    start, end = trip_window(db, booking)
    col = CustomerCabBooking.driver_id if driver_id is not None else CustomerCabBooking.vehicle_id
    others = db.scalars(
        select(CustomerCabBooking).where(
            CustomerCabBooking.status.in_(ACTIVE_TRIP),
            CustomerCabBooking.customer_cab_booking_id != booking.customer_cab_booking_id,
            col == (driver_id if driver_id is not None else vehicle_id),
        )
    ).all()
    hits = []
    for o in others:
        o_start, o_end = trip_window(db, o)
        if o_start < end and start < o_end:
            hits.append(o.booking_ref)
    return sorted(hits)


def _driver_problems(db: Session, booking: CustomerCabBooking, d: CustomerCabDriver) -> list[str]:
    problems = []
    if d.availability == "inactive":
        problems.append("driver is inactive")
    elif d.availability == "off_duty":
        problems.append("driver is off duty")
    supplier = db.get(CustomerCabSupplier, d.supplier_id)
    if supplier is None or supplier.status != "active":
        problems.append("driver's supplier is inactive")
    pickup_day = pricing.to_ist(_aware(booking.pickup_at)).date()
    if d.licence_expiry is None or d.licence_expiry < pickup_day:
        problems.append("driver's licence is not valid on the pickup date")
    clash = _conflicts(db, booking, driver_id=d.customer_cab_driver_id)
    if clash:
        problems.append("driver is already on " + ", ".join(clash) + " at that time")
    return problems


def _vehicle_problems(db: Session, booking: CustomerCabBooking, v: CustomerCabVehicle) -> list[str]:
    problems = []
    if v.availability == "inactive":
        problems.append("vehicle is inactive")
    elif v.availability == "maintenance":
        problems.append("vehicle is in maintenance")
    supplier = db.get(CustomerCabSupplier, v.supplier_id)
    if supplier is None or supplier.status != "active":
        problems.append("vehicle's supplier is inactive")
    if v.category != booking.category:
        problems.append(f"vehicle is a {v.category}; the customer booked a {booking.category}")
    if int(v.seats) < int(booking.passengers):
        problems.append(f"vehicle seats {v.seats}; the booking is for {booking.passengers}")
    model = db.scalar(select(CustomerCabModel).where(CustomerCabModel.code == booking.model_code))
    if model is not None and model.is_exact_model and v.model_id != model.customer_cab_model_id:
        problems.append(f"the customer booked exactly a {model.name}")
    clash = _conflicts(db, booking, vehicle_id=v.customer_cab_vehicle_id)
    if clash:
        problems.append("vehicle is already on " + ", ".join(clash) + " at that time")
    return problems


def assignable(db: Session, booking_ref: str) -> dict:
    b = booking_by_ref(db, booking_ref)
    if b is None:
        raise CabAdminError("not_found", "No such cab booking.", 404)
    drivers = db.scalars(select(CustomerCabDriver).where(CustomerCabDriver.availability != "inactive")
                         .order_by(CustomerCabDriver.full_name)).all()
    vehicles = db.scalars(select(CustomerCabVehicle).where(CustomerCabVehicle.availability != "inactive")
                          .order_by(CustomerCabVehicle.registration_norm)).all()
    d_rows = []
    for d in drivers:
        problems = _driver_problems(db, b, d)
        d_rows.append({"id": d.customer_cab_driver_id, "full_name": d.full_name, "phone": d.phone,
                       "supplier_id": d.supplier_id, "default_vehicle_id": d.vehicle_id,
                       "licence_expiry": d.licence_expiry, "availability": d.availability,
                       "eligible": not problems, "reasons": problems})
    v_rows = []
    for v in vehicles:
        problems = _vehicle_problems(db, b, v)
        v_rows.append({"id": v.customer_cab_vehicle_id, "registration_no": v.registration_no,
                       "supplier_id": v.supplier_id, "category": v.category, "seats": v.seats,
                       "availability": v.availability, "eligible": not problems, "reasons": problems})
    key = lambda r: (not r["eligible"],)  # noqa: E731 - eligible first, stable otherwise
    start, end = trip_window(db, b)
    return {"booking_ref": b.booking_ref, "status": b.status, "window": {"start": start, "end": end},
            "drivers": sorted(d_rows, key=key), "vehicles": sorted(v_rows, key=key),
            "note": "A driver and vehicle must belong to the same supplier."}


def assign(db: Session, booking_ref: str, driver_id: int, vehicle_id: int, actor, note: str | None = None) -> dict:
    """Assign (or reassign) a driver and vehicle. Returns what changed."""
    b = _lock_booking(db, booking_ref)
    if b.status not in ("confirmed", "driver_assigned"):
        raise CabAdminError("wrong_state", f"A driver can be assigned only to a confirmed booking; this one is "
                            f"{b.status.replace('_', ' ')}.", 409)
    _start, end = trip_window(db, b)
    if end < _now():
        raise CabAdminError("trip_over", "This trip's time has passed; mark it completed or no-show instead.", 409)
    # LOCK ORDER: booking -> vehicle -> driver (the fleet service locks one row at a time).
    vehicle = fleet._lock(db, CustomerCabVehicle, vehicle_id, "vehicle")
    driver = fleet._lock(db, CustomerCabDriver, driver_id, "driver")
    problems = _vehicle_problems(db, b, vehicle) + _driver_problems(db, b, driver)
    if driver.supplier_id != vehicle.supplier_id:
        problems.append("driver and vehicle belong to different suppliers")
    if problems:
        raise CabAdminError("not_assignable", "Cannot assign: " + "; ".join(problems) + ".", 409)

    previous = {"status": b.status, "driver_id": b.driver_id, "vehicle_id": b.vehicle_id, "supplier_id": b.supplier_id}
    if b.driver_id == driver.customer_cab_driver_id and b.vehicle_id == vehicle.customer_cab_vehicle_id:
        return {"changed": False, "previous": previous, "booking": b}
    reassigned = b.status == "driver_assigned"
    b.driver_id = driver.customer_cab_driver_id
    b.vehicle_id = vehicle.customer_cab_vehicle_id
    b.supplier_id = vehicle.supplier_id
    b.assigned_at = _now()
    b.status = "driver_assigned"
    text = f"Driver {driver.full_name} · {vehicle.registration_no}"
    _event(db, b, "driver_reassigned" if reassigned else "driver_assigned", actor=actor,
           from_status=previous["status"], to_status=b.status, note=text)
    if note:
        _event(db, b, "note", actor=actor, note=note, visible=False)
    _notify(db, b, "general",
            f"{'Driver changed' if reassigned else 'Driver assigned'}: {vehicle.registration_no}",
            f"{driver.full_name} will drive your {b.model_name} ({vehicle.registration_no}) for {b.booking_ref}.")
    db.flush()
    return {"changed": True, "reassigned": reassigned, "previous": previous, "booking": b}


def unassign(db: Session, booking_ref: str, actor, note: str | None = None) -> dict:
    b = _lock_booking(db, booking_ref)
    if b.status != "driver_assigned":
        raise CabAdminError("wrong_state", "Only a booking with an assigned driver (not yet on the trip) can be "
                            "unassigned.", 409)
    previous = {"status": b.status, "driver_id": b.driver_id, "vehicle_id": b.vehicle_id, "supplier_id": b.supplier_id}
    b.driver_id = b.vehicle_id = b.supplier_id = None
    b.assigned_at = None
    b.status = "confirmed"
    _event(db, b, "driver_unassigned", actor=actor, from_status="driver_assigned", to_status="confirmed",
           note="Your driver is being changed; we will share the new driver's details shortly.")
    if note:
        _event(db, b, "note", actor=actor, note=note, visible=False)
    db.flush()
    return {"previous": previous, "booking": b}


# ===========================================================================
# Trip statuses
# ===========================================================================
def _release(db: Session, booking: CustomerCabBooking) -> None:
    """After a trip ends, put its driver and vehicle back on the road, unless
    another trip has them on the road right now."""
    for model, col, pk in ((CustomerCabDriver, CustomerCabBooking.driver_id, booking.driver_id),
                           (CustomerCabVehicle, CustomerCabBooking.vehicle_id, booking.vehicle_id)):
        if pk is None:
            continue
        row = db.get(model, pk)
        if row is None or row.availability != "on_trip":
            continue
        still = db.scalar(select(func.count()).where(
            col == pk, CustomerCabBooking.status == "on_trip",
            CustomerCabBooking.customer_cab_booking_id != booking.customer_cab_booking_id))
        if not still:
            row.availability = "available"


def change_status(db: Session, booking_ref: str, new_status: str, actor, note: str | None = None) -> dict:
    new_status = (new_status or "").strip().lower()
    if new_status == "confirmed":
        return _confirm(db, booking_ref, actor)
    if new_status == "cancelled":
        raise CabAdminError("use_cancel", "Cancel through the cancel action, which also opens the refund.", 409)
    if new_status == "driver_assigned":
        raise CabAdminError("use_assign", "Assign a driver and vehicle through the assign action.", 409)
    if new_status == "pending":
        raise CabAdminError("not_allowed", "A booking cannot be moved back to pending.", 409)
    if new_status not in ("on_trip", "completed", "no_show"):
        raise CabAdminError("invalid_status", f"Unknown status {new_status!r}.", 400)

    b = _lock_booking(db, booking_ref)
    previous = b.status
    now = _now()
    if new_status == "on_trip":
        if previous != "driver_assigned" or b.driver_id is None or b.vehicle_id is None:
            raise CabAdminError("wrong_state", "A trip can start only once a driver and vehicle are assigned.", 409)
        if now < _aware(b.pickup_at) - START_EARLY:
            raise CabAdminError("too_early", "This trip's pickup is more than two hours away.", 409)
        vehicle = fleet._lock(db, CustomerCabVehicle, b.vehicle_id, "vehicle")
        driver = fleet._lock(db, CustomerCabDriver, b.driver_id, "driver")
        b.started_at = now
        vehicle.availability = "on_trip" if vehicle.availability == "available" else vehicle.availability
        driver.availability = "on_trip" if driver.availability == "available" else driver.availability
        _event(db, b, "trip_started", actor=actor, from_status=previous, to_status=new_status,
               note="Your trip has started.")
    elif new_status == "completed":
        # Owner decision D2: cab trips (only) may be completed -- the trip has a
        # recorded start, an assigned driver and a vehicle.
        if previous != "on_trip":
            raise CabAdminError("wrong_state", "Only a trip that is under way can be completed.", 409)
        b.completed_at = now
        _event(db, b, "trip_completed", actor=actor, from_status=previous, to_status=new_status,
               note="Trip completed. Thank you for riding with us.")
    else:  # no_show
        if previous not in ("confirmed", "driver_assigned"):
            raise CabAdminError("wrong_state", f"A booking that is {previous.replace('_', ' ')} cannot be marked "
                                "a no-show.", 409)
        if now < _aware(b.pickup_at):
            raise CabAdminError("too_early", "A no-show can be recorded only after the pickup time.", 409)
        _event(db, b, "no_show", actor=actor, from_status=previous, to_status=new_status,
               note="Marked as a no-show: the rider was not at the pickup point.")
    b.status = new_status
    if new_status == "completed":
        _release(db, b)
    if note:
        _event(db, b, "note", actor=actor, note=note, visible=False)
    db.flush()
    return {"previous": previous, "booking": b}


def _confirm(db: Session, booking_ref: str, actor) -> dict:
    """pending -> confirmed ONLY through the cab ``confirm_booking`` (the one
    writer of CONFIRMED). No payment is created, captured or verified here."""
    from app.services import payment_verification_cab_service as verify  # noqa: PLC0415 - import cycle

    b = booking_by_ref(db, booking_ref)
    if b is None:
        raise CabAdminError("not_found", "No such cab booking.", 404)
    if b.status != "pending":
        raise CabAdminError("wrong_state", f"Only a pending booking can be confirmed; this one is "
                            f"{b.status.replace('_', ' ')}.", 409)
    payment = cab_bookings.captured_payment(db, b)
    if payment is None:
        raise CabAdminError("no_captured_payment", "This booking has no captured payment, so it cannot be "
                            "confirmed. Bookings are confirmed by payment verification.", 409)
    db.refresh(payment, with_for_update=True)  # LOCK ORDER payment -> booking, as confirm_booking documents
    if not verify.confirm_booking(db, payment, b):
        raise CabAdminError("not_confirmed", "The booking could not be confirmed: the captured payment does not "
                            "match the booking total. Check the payment.", 409)
    db.flush()
    return {"previous": "pending", "booking": b}


def add_note(db: Session, booking_ref: str, note: str, actor) -> CustomerCabBookingEvent:
    b = booking_by_ref(db, booking_ref)
    if b is None:
        raise CabAdminError("not_found", "No such cab booking.", 404)
    text = " ".join((note or "").split())
    if not text:
        raise CabAdminError("required", "Write a note.")
    row = _event(db, b, "note", actor=actor, note=text[:2000], visible=False)
    db.flush()
    return row


# ===========================================================================
# Cancellation and the refund hand-off
# ===========================================================================
def cancel_core(db: Session, b: CustomerCabBooking, *, actor=None, actor_name: str | None = None,
                reason: str) -> str:
    """Cancel a LOCKED booking as the operator. Status, stamps and one timeline
    event; no refund request, notification or audit (callers add those).
    Shared by the cab desk and the generic cancellation-request approval."""
    if b.status == "cancelled":
        raise CabAdminError("already_cancelled", "This booking is already cancelled.", 409)
    if b.status not in ADMIN_CANCELLABLE:
        raise CabAdminError("not_cancellable", f"A booking that is {b.status.replace('_', ' ')} cannot be "
                            "cancelled.", 409)
    previous = b.status
    b.status = "cancelled"
    b.cancelled_at = _now()
    b.cancelled_by = "admin"
    b.cancel_reason = reason[:500]
    _event(db, b, "cancelled", actor=actor, actor_name=actor_name, from_status=previous, to_status="cancelled",
           note=f"Cancelled by JackpotsWorld support: {reason}"[:2000])
    return previous


def ensure_refund_request(db: Session, b: CustomerCabBooking, amount: Decimal, *, notes: str,
                          reason: str) -> CustomerCancellationRequest:
    """One OPEN shared cancellation request for this booking with a refund amount.

    An existing open request is reused (never a second one): a customer's
    ``requested`` one is moved to ``approved`` (the booking IS cancelled), and an
    amount is filled in only where none was set -- an amount already saved is
    the desk's decision and is not overwritten here."""
    from app.services import customer_cancellation_admin_service as cancellations  # noqa: PLC0415

    req = db.scalar(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.booking_ref == b.booking_ref,
            CustomerCancellationRequest.status.in_(_OPEN_REQUEST),
        ).order_by(CustomerCancellationRequest.created_at.desc()).with_for_update()
    )
    if req is None:
        req = CustomerCancellationRequest(
            cancellation_ref=cancellations.next_reference(db), customer_id=b.customer_id, product=PRODUCT,
            booking_ref=b.booking_ref, reason=reason[:1000], status="approved", refund_amount=amount,
            admin_notes=notes[:1000],
        )
        db.add(req)
    else:
        if req.status == "requested":
            req.status = "approved"
        if req.refund_amount is None:
            req.refund_amount = amount
        req.admin_notes = ((req.admin_notes + " | ") if req.admin_notes else "") + notes
        req.admin_notes = req.admin_notes[:1000]
    db.flush()
    return req


def policy_refund_for_request(db: Session, b: CustomerCabBooking, requested_at: dt.datetime | None) -> Decimal | None:
    """Default refund when the desk approves a CUSTOMER's generic cancellation
    request for a cab without entering an amount: the booking's own frozen
    cancellation policy, judged at the moment the customer asked (so a slow
    approval never costs them). ``None`` when nothing was captured. Deliberately
    not the operator's full-refund default (D5): otherwise the generic form
    would bypass the late-cancellation charge the online Cancel applies."""
    paid = cab_bookings.captured_payment(db, b)
    if paid is None:
        return None
    pol = cab_bookings.refund_policy(b, Decimal(str(paid.amount)), now=_aware(requested_at) if requested_at else None)
    return Decimal(str(pol["refund"])).quantize(Decimal("0.01"))


def cancel_by_admin(db: Session, booking_ref: str, *, reason: str, refund_amount: Decimal | None, actor) -> dict:
    """The cab desk's Cancel. Owner decision D5: with a captured payment the
    refund defaults to the FULL amount (the operator cancelled, not the rider);
    a different figure may be given here or set later on the cancellation desk
    before any money goes."""
    reason = " ".join((reason or "").split())
    if len(reason) < 3:
        raise CabAdminError("required", "Give a reason for the cancellation.")
    b = _lock_booking(db, booking_ref)
    paid = cab_bookings.captured_payment(db, b)
    paid_amount = Decimal(str(paid.amount)) if paid is not None else Decimal(0)
    if refund_amount is not None:
        refund_amount = Decimal(str(refund_amount)).quantize(Decimal("0.01"))
        if paid is None and refund_amount > 0:
            raise CabAdminError("no_captured_payment", "This booking has no captured payment to refund.", 409)
        if refund_amount < 0 or refund_amount > paid_amount:
            raise CabAdminError("invalid_amount", f"The refund must be between 0 and the {paid_amount} paid.", 400)
    previous = cancel_core(db, b, actor=actor, reason=reason)
    request = None
    if paid is not None:
        amount = paid_amount if refund_amount is None else refund_amount
        request = ensure_refund_request(
            db, b, amount, reason=reason,
            notes=(f"Cancelled by {getattr(actor, 'full_name', 'support')} from the cab desk. Refund "
                   f"{amount} of {paid_amount} {paid.currency} ({'full refund' if amount == paid_amount else 'set by admin'}). "
                   "Refund not yet issued."),
        )
    customer = db.get(Customer, b.customer_id)
    if customer is not None:
        customer_audit_service.log(
            db, customer, "Cab booking cancelled by support", module="Bookings",
            description=(f"{b.booking_ref} cancelled by {getattr(actor, 'full_name', 'support')}: {reason}"
                         + (f"; refund {request.refund_amount} owed on {request.cancellation_ref}" if request else ""))[:1000],
            commit=False,
        )
    _notify(db, b, "booking_cancelled", "Booking cancelled",
            f"{b.booking_ref} has been cancelled."
            + (" Your refund will be processed to your original payment method." if request is not None
               and request.refund_amount and Decimal(str(request.refund_amount)) > 0 else ""))
    db.flush()
    return {"previous": previous, "booking": b, "request": request}


def record_capture_after_cancellation(db: Session, b: CustomerCabBooking, payment: CustomerCabBookingPayment) -> None:
    """A payment was captured on a booking that is ALREADY cancelled (the rider
    cancelled while the checkout was still in flight). The booking is NOT
    revived. The money is owed back in full (owner decision D5): a shared
    cancellation request is opened -- or the open one reused -- so the refund
    goes through the normal maker-checker desk. Called inside the verifier's
    transaction; nothing is committed here. Idempotent per payment: a replayed
    verification finds its own marker event and does nothing."""
    marker = f"[payment:{payment.customer_cab_booking_payment_id}]"
    seen = db.scalar(select(func.count()).where(
        CustomerCabBookingEvent.cab_booking_id == b.customer_cab_booking_id,
        CustomerCabBookingEvent.event_type == "payment_after_cancellation",
        CustomerCabBookingEvent.note.like(f"%{marker}%")))
    if seen:
        return
    amount = Decimal(str(payment.amount))
    req = ensure_refund_request(
        db, b, amount, reason="Payment captured after the booking was cancelled",
        notes=(f"Payment {payment.customer_cab_booking_payment_id} ({payment.currency} {payment.amount}) was "
               "captured AFTER the booking was cancelled. Full refund owed. Refund not yet issued."),
    )
    _event(db, b, "payment_after_cancellation", actor_type="system", actor_name="Payment verification",
           note=(f"Payment of {payment.currency} {payment.amount} captured after cancellation; booking stays "
                 f"cancelled. Refund on {req.cancellation_ref} (amount {req.refund_amount}). {marker}"),
           visible=False)
    db.flush()


# ===========================================================================
# Reads: list, detail
# ===========================================================================
def _payment_state(statuses: list[str]) -> str:
    if _CAPTURED in statuses:
        return "captured"
    if _REFUNDED in statuses:
        return "refunded"
    return statuses[0] if statuses else "unpaid"


#: Whether the current CAB_SUPPLIER setting makes this a demo (mock) run,
#: not a real TripJack call — shown alongside every TripJack-sourced
#: booking so a mock confirmation is never mistaken for a live one.
def _is_demo_run() -> bool:
    return cab_supplier_service.active_provider() == cab_supplier_service.MOCK


def list_bookings(db: Session, *, search: str | None = None, status: str | None = None,
                  trip_type: str | None = None, category: str | None = None, supplier_id: int | None = None,
                  driver_id: int | None = None, vehicle_id: int | None = None, unassigned: bool = False,
                  pickup_from: dt.date | None = None, pickup_to: dt.date | None = None,
                  payment_status: str | None = None, source_supplier: str | None = None,
                  page: int = 1, page_size: int = 25) -> dict:
    B = CustomerCabBooking
    q = select(B, Customer).join(Customer, Customer.customer_id == B.customer_id)
    if status:
        q = q.where(B.status == status)
    if trip_type:
        q = q.where(B.trip_type == trip_type)
    if category:
        q = q.where(B.category == category)
    if supplier_id:
        q = q.where(B.supplier_id == supplier_id)
    if source_supplier:
        q = q.where(B.source_supplier == source_supplier)
    if driver_id:
        q = q.where(B.driver_id == driver_id)
    if vehicle_id:
        q = q.where(B.vehicle_id == vehicle_id)
    if unassigned:
        q = q.where(B.status == "confirmed", B.driver_id.is_(None))
    if pickup_from:
        q = q.where(B.pickup_at >= dt.datetime.combine(pickup_from, dt.time(0, 0), tzinfo=IST))
    if pickup_to:
        q = q.where(B.pickup_at < dt.datetime.combine(pickup_to + dt.timedelta(days=1), dt.time(0, 0), tzinfo=IST))
    if payment_status:
        P = CustomerCabBookingPayment
        has = lambda st: select(P.customer_cab_booking_payment_id).where(  # noqa: E731
            P.cab_booking_id == B.customer_cab_booking_id, P.status == st).exists()
        if payment_status == "captured":
            q = q.where(has(_CAPTURED))
        elif payment_status == "refunded":
            q = q.where(has(_REFUNDED), ~has(_CAPTURED))
        elif payment_status == "unpaid":
            q = q.where(~has(_CAPTURED), ~has(_REFUNDED))
        else:
            raise CabAdminError("invalid_filter", "payment_status is captured, refunded or unpaid.")
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(B.booking_ref.ilike(like), Customer.full_name.ilike(like), Customer.email.ilike(like),
                        Customer.mobile.ilike(like), B.contact_phone.ilike(like), B.contact_name.ilike(like),
                        B.pickup_name.ilike(like), B.drop_name.ilike(like)))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = db.execute(q.order_by(B.pickup_at.desc(), B.customer_cab_booking_id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()

    ids = [b.customer_cab_booking_id for b, _c in rows]
    pays: dict[int, list[str]] = {}
    if ids:
        for bid, st in db.execute(select(CustomerCabBookingPayment.cab_booking_id, CustomerCabBookingPayment.status)
                                  .where(CustomerCabBookingPayment.cab_booking_id.in_(ids))
                                  .order_by(CustomerCabBookingPayment.created_at.desc())).all():
            pays.setdefault(bid, []).append(str(getattr(st, "value", st)))
    demo_run = _is_demo_run()
    items = []
    for b, c in rows:
        driver = db.get(CustomerCabDriver, b.driver_id) if b.driver_id else None
        vehicle = db.get(CustomerCabVehicle, b.vehicle_id) if b.vehicle_id else None
        source_supplier_value = getattr(b, "source_supplier", None) or "fleet"
        items.append({
            "booking_ref": b.booking_ref, "status": b.status, "trip_type": b.trip_type,
            "pickup_name": b.pickup_name, "drop_name": b.drop_name, "pickup_at": b.pickup_at,
            "model_name": b.model_name, "category": b.category, "passengers": b.passengers,
            "customer": {"id": c.customer_id, "name": c.full_name, "email": c.email},
            "contact_name": b.contact_name, "contact_phone": b.contact_phone,
            "total_amount": _num(b.total_amount), "currency": b.currency,
            "payment_status": _payment_state(pays.get(b.customer_cab_booking_id, [])),
            "driver": {"id": driver.customer_cab_driver_id, "name": driver.full_name} if driver else None,
            "vehicle": ({"id": vehicle.customer_cab_vehicle_id, "registration_no": vehicle.registration_no}
                        if vehicle else None),
            "created_at": b.created_at,
            "source_supplier": source_supplier_value,
            "tripjack_booking_status": getattr(b, "tripjack_booking_status", None),
            "tripjack_booking_id": getattr(b, "tripjack_booking_id", None),
            "pending_tripjack_confirmation": (
                source_supplier_value == "tripjack"
                and getattr(b, "tripjack_booking_status", None) in (None, "not_started", "creation_failed")
            ),
            #: True only when a TripJack-sourced row's vendor side ran against
            #: the mock supplier, never a real TripJack call — see
            #: ``_is_demo_run``. Never set for a fleet booking.
            "tripjack_demo": source_supplier_value == "tripjack" and demo_run,
        })
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "total_pages": max(1, math.ceil(total / page_size))}


_FARE = ("distance_km", "billable_km", "duration_min", "base_fare", "km_charge", "driver_allowance",
         "night_charge", "toll_charge", "airport_fee", "subtotal", "gst_pct", "gst", "discount", "total_amount")


def _payment_dict(p: CustomerCabBookingPayment) -> dict:
    return {"id": p.customer_cab_booking_payment_id, "status": str(getattr(p.status, "value", p.status)),
            "amount": _num(p.amount), "currency": p.currency, "provider": p.provider,
            "provider_order_id": p.provider_order_id, "provider_payment_id": p.provider_payment_id,
            "paid_at": getattr(p, "paid_at", None), "created_at": p.created_at}


def get_booking(db: Session, booking_ref: str) -> dict:
    from app.services import customer_refund_service as refunds  # noqa: PLC0415 - import cycle

    b = booking_by_ref(db, booking_ref)
    if b is None:
        raise CabAdminError("not_found", "No such cab booking.", 404)
    c = db.get(Customer, b.customer_id)
    driver = db.get(CustomerCabDriver, b.driver_id) if b.driver_id else None
    vehicle = db.get(CustomerCabVehicle, b.vehicle_id) if b.vehicle_id else None
    supplier = db.get(CustomerCabSupplier, b.supplier_id) if b.supplier_id else None
    events = db.scalars(select(CustomerCabBookingEvent)
                        .where(CustomerCabBookingEvent.cab_booking_id == b.customer_cab_booking_id)
                        .order_by(CustomerCabBookingEvent.created_at, CustomerCabBookingEvent.customer_cab_booking_event_id)
                        ).all()
    requests = db.scalars(select(CustomerCancellationRequest)
                          .where(CustomerCancellationRequest.booking_ref == b.booking_ref)
                          .order_by(CustomerCancellationRequest.created_at.desc())).all()
    start, end = trip_window(db, b)
    source_supplier_value = getattr(b, "source_supplier", None) or "fleet"
    return {
        "booking_ref": b.booking_ref, "status": b.status, "trip_type": b.trip_type,
        "trip_label": pricing.TRIP_LABELS.get(b.trip_type, b.trip_type),
        "source_supplier": source_supplier_value,
        "tripjack_booking_status": getattr(b, "tripjack_booking_status", None),
        "tripjack_booking_id": getattr(b, "tripjack_booking_id", None),
        "pending_tripjack_confirmation": (
            source_supplier_value == "tripjack"
            and getattr(b, "tripjack_booking_status", None) in (None, "not_started", "creation_failed")
        ),
        #: See the identical field on list_bookings' items — never set for a
        #: fleet booking, and never means the vendor call was real.
        "tripjack_demo": source_supplier_value == "tripjack" and _is_demo_run(),
        "pickup": {"code": b.pickup_code, "name": b.pickup_name, "address": b.pickup_address},
        "drop": {"code": b.drop_code, "name": b.drop_name, "address": b.drop_address},
        "airport_direction": b.airport_direction, "pickup_at": b.pickup_at, "return_date": b.return_date,
        "rental_package_code": b.rental_package_code, "passengers": b.passengers,
        "model": {"code": b.model_code, "name": b.model_name, "category": b.category, "seats": b.seats},
        "customer": ({"id": c.customer_id, "name": c.full_name, "email": c.email, "mobile": c.mobile}
                     if c else None),
        "contact": {"name": b.contact_name, "phone": b.contact_phone, "email": b.contact_email},
        "notes": b.notes,
        "fare": {k: _num(getattr(b, k)) for k in _FARE},
        "currency": b.currency, "coupon_code": getattr(b, "coupon_code", None),
        "cancellation_policy": b.cancellation_policy,
        "window": {"start": start, "end": end},
        "assignment": {
            "driver": ({"id": driver.customer_cab_driver_id, "name": driver.full_name, "phone": driver.phone,
                        "licence_expiry": driver.licence_expiry} if driver else None),
            "vehicle": ({"id": vehicle.customer_cab_vehicle_id, "registration_no": vehicle.registration_no,
                         "category": vehicle.category} if vehicle else None),
            "supplier": ({"id": supplier.customer_cab_supplier_id, "name": supplier.name,
                          "commission_pct": _num(supplier.commission_pct)} if supplier else None),
            "assigned_at": b.assigned_at,
        },
        "times": {"created_at": b.created_at, "confirmed_at": getattr(b, "confirmed_at", None),
                  "started_at": b.started_at, "completed_at": b.completed_at, "cancelled_at": b.cancelled_at},
        "cancelled_by": b.cancelled_by, "cancel_reason": b.cancel_reason,
        "payments": [_payment_dict(p) for p in payment_rows(db, b)],
        "cancellations": [{"cancellation_ref": r.cancellation_ref, "status": r.status,
                           "refund_amount": _num(r.refund_amount), "reason": r.reason,
                           "admin_notes": r.admin_notes, "created_at": r.created_at,
                           "refund": refunds.refund_overview(db, r.cancellation_ref)} for r in requests],
        "refund_status": cab_bookings.refund_status(db, b),
        "timeline": [{"id": e.customer_cab_booking_event_id, "type": e.event_type, "from_status": e.from_status,
                      "to_status": e.to_status, "note": e.note, "actor_type": e.actor_type,
                      "actor_name": e.actor_name, "visible_to_customer": bool(e.visible_to_customer),
                      "at": e.created_at} for e in events],
    }


# ===========================================================================
# Dashboard
# ===========================================================================
def _ist_day(value: dt.datetime | None) -> dt.date | None:
    return pricing.to_ist(_aware(value)).date() if value is not None else None


def dashboard(db: Session, *, date_from: dt.date | None = None, date_to: dt.date | None = None) -> dict:
    today = fleet.today_ist()
    date_to = date_to or today
    date_from = date_from or (date_to - dt.timedelta(days=29))
    if date_from > date_to:
        raise CabAdminError("invalid_range", "The start date is after the end date.")
    if (date_to - date_from).days > 89:
        raise CabAdminError("invalid_range", "Choose a range of at most 90 days.")
    in_range = lambda d: d is not None and date_from <= d <= date_to  # noqa: E731

    bookings = db.scalars(select(CustomerCabBooking)).all()
    payments = db.scalars(select(CustomerCabBookingPayment)).all()
    by_booking: dict[int, list[CustomerCabBookingPayment]] = {}
    for p in payments:
        by_booking.setdefault(p.cab_booking_id, []).append(p)

    status_all: dict[str, int] = {}
    status_range: dict[str, int] = {}
    cancelled_by: dict[str, int] = {}
    trend = {date_from + dt.timedelta(days=i): {"bookings": 0, "revenue": Decimal(0)}
             for i in range((date_to - date_from).days + 1)}
    today_pickups, unassigned_soon, review = 0, [], []
    now = _now()
    for b in bookings:
        status_all[b.status] = status_all.get(b.status, 0) + 1
        created = _ist_day(b.created_at)
        if in_range(created):
            status_range[b.status] = status_range.get(b.status, 0) + 1
            trend[created]["bookings"] += 1
        if b.status == "cancelled" and in_range(_ist_day(b.cancelled_at)):
            key = b.cancelled_by or "unknown"
            cancelled_by[key] = cancelled_by.get(key, 0) + 1
        if _ist_day(b.pickup_at) == today and b.status not in ("cancelled",):
            today_pickups += 1
        if b.status == "confirmed" and b.driver_id is None and _aware(b.pickup_at) <= now + dt.timedelta(hours=24):
            unassigned_soon.append({"booking_ref": b.booking_ref, "pickup_at": b.pickup_at,
                                    "pickup_name": b.pickup_name, "category": b.category})
        mine = by_booking.get(b.customer_cab_booking_id, [])
        captured = [p for p in mine if str(getattr(p.status, "value", p.status)) == _CAPTURED]
        if len(captured) > 1:
            review.append({"kind": "multiple_captures", "booking_ref": b.booking_ref,
                           "detail": f"{len(captured)} captured payments; refunds are blocked until one is chosen."})
        if captured and b.status == "pending":
            review.append({"kind": "captured_not_confirmed", "booking_ref": b.booking_ref,
                           "detail": "A payment is captured but the booking is still pending (amount mismatch?)."})
        if captured and b.status == "cancelled":
            late = [p for p in captured if b.cancelled_at is not None and getattr(p, "paid_at", None) is not None
                    and _aware(p.paid_at) > _aware(b.cancelled_at)]
            if late:
                review.append({"kind": "captured_after_cancellation", "booking_ref": b.booking_ref,
                               "detail": "Payment captured after the booking was cancelled; refund owed in full."})
            has_req = db.scalar(select(func.count()).where(
                CustomerCancellationRequest.booking_ref == b.booking_ref,
                CustomerCancellationRequest.status.in_(_OPEN_REQUEST + ("refunded",))))
            if not has_req:
                review.append({"kind": "refund_owed_without_request", "booking_ref": b.booking_ref,
                               "detail": "Cancelled holding a captured payment, but no refund is open."})
        if b.status in ADMIN_CANCELLABLE[1:] and _aware(b.pickup_at) < now - dt.timedelta(hours=12):
            review.append({"kind": "stale_trip", "booking_ref": b.booking_ref,
                           "detail": "Pickup was over 12 hours ago; mark the trip started, completed or no-show."})

    revenue_captured = Decimal(0)
    pay_status: dict[str, dict] = {}
    for p in payments:
        st = str(getattr(p.status, "value", p.status))
        if in_range(_ist_day(p.created_at)):
            row = pay_status.setdefault(st, {"count": 0, "amount": Decimal(0)})
            row["count"] += 1
            row["amount"] += Decimal(str(p.amount or 0))
        paid_day = _ist_day(getattr(p, "paid_at", None))
        if st in (_CAPTURED, _REFUNDED) and in_range(paid_day):
            revenue_captured += Decimal(str(p.amount or 0))
            trend[paid_day]["revenue"] += Decimal(str(p.amount or 0))

    attempts = db.scalars(select(CustomerRefundAttempt).where(
        CustomerRefundAttempt.payment_table == cab_bookings.PAYMENT_TABLE)).all()
    refunded = Decimal(0)
    awaiting_approval = 0
    attempt_status: dict[str, int] = {}
    for a in attempts:
        attempt_status[a.status] = attempt_status.get(a.status, 0) + 1
        if a.status == "succeeded" and in_range(_ist_day(a.updated_at or a.created_at)):
            refunded += Decimal(a.amount_minor) / 100
        if a.status == "pending" and a.approval_required and a.approved_by_user_id is None:
            awaiting_approval += 1
    req_status: dict[str, int] = {}
    for st, n in db.execute(select(CustomerCancellationRequest.status, func.count())
                            .where(CustomerCancellationRequest.product == PRODUCT)
                            .group_by(CustomerCancellationRequest.status)).all():
        req_status[st] = n

    expiring = db.scalars(select(CustomerCabDriver).where(
        CustomerCabDriver.availability != "inactive",
        CustomerCabDriver.licence_expiry <= today + dt.timedelta(days=30))).all()
    for d in expiring:
        review.append({"kind": "licence_expiring", "driver_id": d.customer_cab_driver_id,
                       "detail": f"{d.full_name}'s licence {'expired' if d.licence_expiry < today else 'expires'} "
                                 f"on {d.licence_expiry.isoformat()}."})

    return {
        "range": {"from": date_from, "to": date_to},
        "totals": {"bookings": len(bookings), "by_status": status_all},
        "in_range": {"bookings": sum(status_range.values()), "by_status": status_range},
        "today": {"pickups": today_pickups},
        "unassigned_within_24h": sorted(unassigned_soon, key=lambda r: _aware(r["pickup_at"])),
        "revenue": {"captured": _num(revenue_captured), "refunded": _num(refunded),
                    "net": _num(revenue_captured - refunded), "currency": "INR"},
        "payments": {k: {"count": v["count"], "amount": _num(v["amount"])} for k, v in pay_status.items()},
        "cancellations": {"total": sum(cancelled_by.values()), "by": cancelled_by},
        "refunds": {"requests_by_status": req_status, "attempts_by_status": attempt_status,
                    "awaiting_second_approval": awaiting_approval},
        "trend": [{"date": d, "bookings": v["bookings"], "revenue": _num(v["revenue"])} for d, v in trend.items()],
        "needs_review": review,
    }
