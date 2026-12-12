"""Creating, reading, cancelling and paying for a customer's cab bookings.

Same disciplines as the package and hotel booking services, which this follows
line for line where the product does not differ:

THE REFERENCE IS REAL. ``JPC000123`` from ``seq_customer_cab_booking_ref`` —
flights ``JPB``, hotels ``JPH``, packages ``JPP``, so a reference alone says
which table it lives in.

THE FARE IS THE SERVER'S. :func:`create_booking` re-prices the trip through
``customer_cab_pricing_service`` and freezes the result (and the cancellation
rules) onto the row, so a later rate-card edit never changes what the customer
was quoted and a cancellation is judged by the rules they booked under.

``pending`` UNTIL A PAYMENT IS VERIFIED. Nothing here sets ``captured`` or
``confirmed``; only ``payment_verification_cab_service`` (the webhook and the
reconcile route) may.

OWNERSHIP IS A FILTER. Every read goes through :func:`get_owned`, which matches
the customer as well as the reference; another customer's ``JPC`` is "not found".
"""
from __future__ import annotations

import datetime as dt
import logging
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models_customer import (
    CAB_CATEGORIES,
    Customer,
    CustomerCabBooking,
    CustomerCabBookingEvent,
    CustomerCabBookingPayment,
    CustomerCabDriver,
    CustomerCabVehicle,
    CustomerCancellationRequest,
    CustomerPaymentStatus,
    CustomerRefundAttempt,
)
from app.services import customer_audit_service
from app.services import customer_cab_pricing_service as pricing
from app.services import customer_cancellation_admin_service as cancellations
from app.services import customer_payment_window as payment_window
from app.services import customer_pricing_service as coupon_pricing
from app.services import payments as payment_providers

logger = logging.getLogger(__name__)

REF_SEQ = "seq_customer_cab_booking_ref"
PRODUCT = "cab"
#: The statuses a customer may still cancel from (cab-data.js canCustomerCancel).
CUSTOMER_CANCELLABLE = ("pending", "confirmed", "driver_assigned")
#: Cancellation-desk statuses that mean "a request is still open".
_OPEN_REQUEST = ("requested", "approved", "refund_processing")
PAYMENT_TABLE = "customer_cab_booking_payments"


class CabBookingError(ValueError):
    """The cab cannot be booked, cancelled or paid for as asked. Customer-safe."""


def next_booking_ref(db: Session) -> str:
    n = db.execute(text(f"SELECT nextval('{REF_SEQ}')")).scalar_one()
    return f"JPC{n:06d}"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _aware(value: dt.datetime | None) -> dt.datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.timezone.utc)


def add_event(
    db: Session, booking: CustomerCabBooking, event_type: str, *, actor_type: str,
    from_status: str | None = None, to_status: str | None = None, note: str | None = None,
    actor_name: str | None = None, visible: bool = True,
) -> CustomerCabBookingEvent:
    row = CustomerCabBookingEvent(
        cab_booking_id=booking.customer_cab_booking_id, event_type=event_type,
        from_status=from_status, to_status=to_status, note=note, actor_type=actor_type,
        actor_name=actor_name, visible_to_customer=visible,
    )
    db.add(row)
    return row


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
def _loaded():
    return (selectinload(CustomerCabBooking.payments), selectinload(CustomerCabBooking.events))


def find_by_idempotency_key(db: Session, customer: Customer, key: str) -> CustomerCabBooking | None:
    """Scoped to the customer as well as the key, matching the unique index —
    looking up by key alone would let one account's key surface another's booking."""
    return db.execute(
        select(CustomerCabBooking).options(*_loaded()).where(
            CustomerCabBooking.customer_id == customer.customer_id,
            CustomerCabBooking.idempotency_key == key,
        )
    ).scalar_one_or_none()


def list_for_customer(db: Session, customer: Customer) -> list[CustomerCabBooking]:
    return list(db.execute(
        select(CustomerCabBooking).options(*_loaded())
        .where(CustomerCabBooking.customer_id == customer.customer_id)
        .order_by(CustomerCabBooking.created_at.desc(), CustomerCabBooking.customer_cab_booking_id.desc())
    ).scalars())


def get_owned(db: Session, customer: Customer, booking_ref: str) -> CustomerCabBooking | None:
    """One booking by reference, scoped to its owner. References are sequential
    and therefore guessable, so ownership is enforced here, server-side."""
    return db.execute(
        select(CustomerCabBooking).options(*_loaded()).where(
            CustomerCabBooking.booking_ref == (booking_ref or "").strip().upper(),
            CustomerCabBooking.customer_id == customer.customer_id,
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------
def _criteria(payload: dict) -> dict:
    return {k: payload.get(k) for k in (
        "trip_type", "pickup_code", "drop_code", "pickup_at", "return_date",
        "rental_package_code", "passengers",
    )}


def _clean(value, limit: int) -> str | None:
    s = (value or "").strip()
    return s[:limit] if s else None


def create_booking(db: Session, customer: Customer, payload: dict) -> tuple[CustomerCabBooking, bool]:
    """Price the trip from scratch, then write it down.

    SUBMITTING TWICE MAKES ONE BOOKING. The ``idempotency_key`` is required; a
    repeat returns the booking already made under it, unchanged. The lookup is
    the fast path — the partial unique index decides a true race, and the loser
    re-reads the winner's row (the 0061 pattern).

    Returns ``(booking, created)``. ``created`` is False whenever the booking
    already existed -- a replay OR the losing side of a race -- so the caller
    audits and notifies exactly once per booking.
    """
    key = (payload.get("idempotency_key") or "").strip()
    if not 8 <= len(key) <= 64:
        raise CabBookingError("A booking needs an idempotency key of 8 to 64 characters.")

    existing = find_by_idempotency_key(db, customer, key)
    if existing is not None:
        return existing, False

    try:
        priced = pricing.price_trip(db, _criteria(payload), payload.get("model_code"), payload.get("coupon_code"))
    except pricing.CabPricingError as exc:
        raise CabBookingError(str(exc)) from exc
    if priced["coupon_error"]:
        raise CabBookingError(priced["coupon_error"])

    contact_name = _clean(payload.get("contact_name"), 120) or _clean(customer.full_name, 120)
    contact_phone = _clean(payload.get("contact_phone"), 30) or _clean(customer.mobile, 30)
    contact_email = _clean(payload.get("contact_email"), 255) or _clean(customer.email, 255)
    if not contact_name:
        raise CabBookingError("Enter the passenger's name.")
    if not contact_phone:
        raise CabBookingError("Enter a phone number the driver can call.")

    trip, model, fare = priced["trip"], priced["model"], priced["fare"]
    pickup, drop = trip["pickup"], trip["drop"]
    snapshot = {
        **pricing.fare_json(fare),
        "rental_package": (
            {"code": trip["package"].code, "hours": trip["package"].hours,
             "included_km": trip["package"].included_km}
            if trip["package"] is not None else None
        ),
        "inclusions": priced["inclusions"], "exclusions": priced["exclusions"],
        "model": pricing.model_json(model),
    }

    booking = CustomerCabBooking(
        booking_ref=next_booking_ref(db),
        customer_id=customer.customer_id,
        status="pending",
        idempotency_key=key,
        trip_type=trip["trip_type"],
        pickup_code=pickup["code"], pickup_name=pickup["name"],
        pickup_address=_clean(payload.get("pickup_address"), 400) or pickup["sub"],
        pickup_lat=pickup["lat"], pickup_lng=pickup["lng"],
        drop_code=drop["code"] if drop else None, drop_name=drop["name"] if drop else None,
        drop_address=(_clean(payload.get("drop_address"), 400) or drop["sub"]) if drop else None,
        drop_lat=drop["lat"] if drop else None, drop_lng=drop["lng"] if drop else None,
        airport_direction=trip["airport_direction"],
        pickup_at=trip["pickup_at"],
        return_date=trip["return_date"],
        rental_package_code=fare["rental_package_code"],
        passengers=trip["passengers"],
        model_code=model.code, model_name=model.name, category=model.category, seats=model.seats,
        contact_name=contact_name, contact_phone=contact_phone, contact_email=contact_email,
        notes=_clean(payload.get("notes"), 1000),
        distance_km=fare["distance_km"], billable_km=fare["billable_km"], duration_min=fare["duration_min"],
        base_fare=fare["base_fare"], km_charge=fare["km_charge"],
        driver_allowance=fare["driver_allowance"], night_charge=fare["night_charge"],
        toll_charge=fare["toll_charge"], airport_fee=fare["airport_fee"],
        subtotal=fare["subtotal"], gst_pct=fare["gst_pct"], gst=fare["gst"],
        discount=fare["discount"], total_amount=fare["total"], currency=fare["currency"],
        coupon_code=fare["coupon_code"], pricing_version=fare["pricing_version"],
        fare_breakdown=snapshot, cancellation_policy=priced["policy"],
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        won = find_by_idempotency_key(db, customer, key)
        if won is not None:
            return won, False
        raise

    # After the idempotent early return, so one booking redeems a code once.
    if fare["coupon_code"]:
        try:
            coupon_pricing.record_redemption(db, fare["coupon_code"])
        except coupon_pricing.PricingError as exc:
            raise CabBookingError(str(exc)) from exc

    add_event(db, booking, "created", actor_type="customer", to_status="pending",
              actor_name=customer.full_name, note="Booking created; awaiting payment.")
    db.flush()
    return booking, True


#: journey_type -> fleet trip_type. Only outstation maps cleanly onto the
#: existing CHECK vocabulary: 'airport' requires airport_direction (a
#: to/from-airport fact TripJack's own data does not carry) and 'rental'
#: requires a rental_package_code (one of OUR fleet packages, which a vendor
#: trip has no equivalent of). Those two stay unsupported here rather than
#: faked — see the error raised below.
_TJ_OUTSTATION_TRIP_TYPE = {"oneway": "oneway", "roundtrip": "round"}


def _tj_category(value: str) -> str:
    """``customer_cab_bookings.category`` keeps the fleet's own CHECK
    vocabulary (it is a display/filter dimension, not booking identity — the
    vendor_id/quotation_id/quote_child_id in ``fare_breakdown`` are what
    actually identify the vehicle TripJack quoted). A vendor category outside
    that vocabulary — the mock supplier's "standard"/"economy" included —
    falls back to a safe default rather than failing the booking."""
    v = (value or "").strip().lower()
    return v if v in CAB_CATEGORIES else "sedan"


def create_tripjack_booking(db: Session, customer: Customer, payload: dict) -> tuple[CustomerCabBooking, bool]:
    """The customer's side of a TripJack-sourced booking: a local ``pending``
    row they pay for through the existing HDFC checkout, exactly like a fleet
    booking (see ``cab_supplier_service``'s module docstring). The vendor
    itself is booked later, by an admin action, through the state machine in
    ``tripjack_cab_booking_lifecycle`` — nothing here calls TripJack's own
    create-booking API.

    THE FARE IS THE SERVER'S, SAME AS THE FLEET PATH: the (vendor_id,
    quotation_id, quote_child_id) the customer picked is re-matched against a
    FRESH TripJack quotes call (``cab_supplier_service.reprice``) — a
    client-sent fare is never trusted.
    """
    from app.schemas.customer_cab_booking import tripjack_quote_criteria
    from app.services import cab_supplier_service as cab_supplier

    key = (payload.get("idempotency_key") or "").strip()
    if not 8 <= len(key) <= 64:
        raise CabBookingError("A booking needs an idempotency key of 8 to 64 characters.")

    existing = find_by_idempotency_key(db, customer, key)
    if existing is not None:
        return existing, False

    journey_type = payload.get("journey_type")
    fleet_trip_type = _TJ_OUTSTATION_TRIP_TYPE.get(payload.get("trip_type")) if journey_type == "outstation" else None
    if fleet_trip_type is None:
        raise CabBookingError(
            "TripJack bookings are only available for outstation trips (one way or round trip) right now."
        )
    return_at = payload.get("return_at")
    if fleet_trip_type == "round" and not return_at:
        raise CabBookingError("Choose a return date for a round trip.")

    try:
        criteria = tripjack_quote_criteria(payload)
        snapshot = cab_supplier.reprice(
            criteria, payload["vendor_id"], payload["quotation_id"], payload["quote_child_id"],
        )
    except cab_supplier.CabSupplierError as exc:
        raise CabBookingError(str(exc)) from exc

    passengers = int(payload.get("passengers") or 1)
    if not 1 <= passengers <= 7:
        raise CabBookingError("Cab bookings take 1 to 7 passengers.")
    if passengers > int(snapshot["seats"]):
        raise CabBookingError("This cab seats fewer passengers than you selected. Please choose a bigger vehicle.")

    contact_name = _clean(payload.get("contact_name"), 120) or _clean(customer.full_name, 120)
    contact_phone = _clean(payload.get("contact_phone"), 30) or _clean(customer.mobile, 30)
    contact_email = _clean(payload.get("contact_email"), 255) or _clean(customer.email, 255)
    if not contact_name:
        raise CabBookingError("Enter the passenger's name.")
    if not contact_phone:
        raise CabBookingError("Enter a phone number the driver can call.")

    origin, destination = criteria["origin"], criteria["destination"]
    pickup_at = pricing.to_ist(payload["pickup_at"])

    booking = CustomerCabBooking(
        booking_ref=next_booking_ref(db),
        customer_id=customer.customer_id,
        status="pending",
        idempotency_key=key,
        source_supplier="tripjack",
        tripjack_booking_status="not_started",
        trip_type=fleet_trip_type,
        pickup_code=_clean(payload["origin"]["place_id"], 40),
        pickup_name=_clean(payload["origin"]["display_address"], 150) or "Pickup location",
        pickup_address=_clean(payload.get("pickup_address"), 400) or _clean(payload["origin"]["display_address"], 400),
        pickup_lat=Decimal(origin.lat), pickup_lng=Decimal(origin.long),
        drop_code=_clean(payload["destination"]["place_id"], 40),
        drop_name=_clean(payload["destination"]["display_address"], 150) or "Drop location",
        drop_address=_clean(payload["destination"]["display_address"], 400),
        drop_lat=Decimal(destination.lat), drop_lng=Decimal(destination.long),
        airport_direction=None,
        pickup_at=pickup_at,
        return_date=pricing.to_ist(return_at).date() if return_at else None,
        rental_package_code=None,
        passengers=passengers,
        model_code=snapshot["model_code"], model_name=snapshot["model_name"],
        category=_tj_category(snapshot["category"]), seats=snapshot["seats"],
        contact_name=contact_name, contact_phone=contact_phone, contact_email=contact_email,
        notes=_clean(payload.get("notes"), 1000),
        distance_km=snapshot["distance_km"], billable_km=snapshot["billable_km"],
        duration_min=snapshot["duration_min"],
        base_fare=snapshot["base_fare"], km_charge=snapshot["km_charge"],
        driver_allowance=snapshot["driver_allowance"], night_charge=snapshot["night_charge"],
        toll_charge=snapshot["toll_charge"], airport_fee=snapshot["airport_fee"],
        subtotal=snapshot["subtotal"], gst_pct=snapshot["gst_pct"], gst=snapshot["gst"],
        discount=snapshot["discount"], total_amount=snapshot["total_amount"], currency=snapshot["currency"],
        coupon_code=None, pricing_version=None,
        fare_breakdown=snapshot["fare_breakdown"], cancellation_policy=snapshot["cancellation_policy"],
        # Frozen at booking time, same basis TripJack's own booking response
        # is later checked against (tripjack_cab_booking_lifecycle rule 2) —
        # never total_amount, which also carries agent_markup_amount.
        vendor_total_fare=snapshot["total_amount"], agent_markup_amount=Decimal("0"),
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        won = find_by_idempotency_key(db, customer, key)
        if won is not None:
            return won, False
        raise

    add_event(db, booking, "created", actor_type="customer", to_status="pending",
              actor_name=customer.full_name, note="Booking created (TripJack); awaiting payment.")
    db.flush()
    return booking, True


# ---------------------------------------------------------------------------
# Payments — read helpers
# ---------------------------------------------------------------------------
def _payments(db: Session, booking: CustomerCabBooking, status: str | None = None):
    q = select(CustomerCabBookingPayment).where(
        CustomerCabBookingPayment.cab_booking_id == booking.customer_cab_booking_id)
    if status:
        q = q.where(CustomerCabBookingPayment.status == status)
    return q


def captured_payment(db: Session, booking: CustomerCabBooking) -> CustomerCabBookingPayment | None:
    return db.execute(_payments(db, booking, CustomerPaymentStatus.CAPTURED.value)).scalars().first()


def refunded_payment(db: Session, booking: CustomerCabBooking) -> CustomerCabBookingPayment | None:
    return db.execute(_payments(db, booking, CustomerPaymentStatus.REFUNDED.value)).scalars().first()


def reconcilable_payment(db: Session, booking: CustomerCabBooking) -> CustomerCabBookingPayment | None:
    """The most recent attempt that was opened at a provider (see the package
    service for why a captured row is returned rather than filtered)."""
    return db.execute(
        _payments(db, booking).where(CustomerCabBookingPayment.provider_order_id.isnot(None))
        .order_by(CustomerCabBookingPayment.created_at.desc(),
                  CustomerCabBookingPayment.customer_cab_booking_payment_id.desc())
    ).scalars().first()


def find_payment_by_idempotency_key(db: Session, booking: CustomerCabBooking, key: str):
    return db.execute(
        _payments(db, booking).where(CustomerCabBookingPayment.idempotency_key == key)
    ).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Cancellation
# ---------------------------------------------------------------------------
def refund_policy(booking: CustomerCabBooking, paid: Decimal, *, now: dt.datetime | None = None) -> dict:
    """cab-data.js ``refundPolicy``, judged by the rules SNAPSHOTTED on the booking."""
    pol = booking.cancellation_policy or {}
    free_h = Decimal(str(pol.get("free_cancel_hours", 6)))
    partial = Decimal(str(pol.get("partial_charge_pct", 25)))
    none_h = Decimal(str(pol.get("no_refund_hours", 2)))
    hours = Decimal(str((_aware(booking.pickup_at) - (now or _now())).total_seconds() / 3600))
    if hours >= free_h:
        pct, rule = Decimal(0), f"Free cancellation (more than {free_h:g} hours before pickup)"
    elif hours >= none_h:
        pct, rule = partial, f"{partial:g}% charge ({none_h:g}–{free_h:g} hours before pickup)"
    else:
        pct, rule = Decimal(100), f"No refund (less than {none_h:g} hours before pickup)"
    charge = (paid * pct / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP) if paid else Decimal(0)
    charge = min(charge, paid)
    return {"paid": paid, "charge_pct": pct, "charge": charge, "refund": paid - charge,
            "rule": rule, "hours_to_pickup": round(float(hours), 2)}


def cancellation_quote(db: Session, booking: CustomerCabBooking) -> dict:
    paid_row = captured_payment(db, booking)
    paid = Decimal(str(paid_row.amount)) if paid_row else Decimal(0)
    pol = refund_policy(booking, paid)
    return {
        "booking_ref": booking.booking_ref,
        "can_cancel": booking.status in CUSTOMER_CANCELLABLE,
        "status": booking.status,
        "paid": pricing._num(pol["paid"]), "charge_pct": pricing._num(pol["charge_pct"]),
        "charge": pricing._num(pol["charge"]), "refund": pricing._num(pol["refund"]),
        "rule": pol["rule"], "currency": booking.currency,
    }


def cancel(db: Session, customer: Customer, booking: CustomerCabBooking, reason: str | None) -> dict:
    """Cancel an eligible booking and hand any refund to the shared desk.

    The booking row is locked first, so a cancellation and a payment capture
    cannot interleave. With a captured payment, a shared
    ``customer_cancellation_requests`` row is written for product ``cab`` —
    status ``approved`` because the booking IS already cancelled (``approved``
    means exactly that on the desk), with the policy's refund amount. No money
    moves here: refunds are executed by ``customer_refund_service`` from the
    admin desk, which is what makes them auditable.
    """
    locked = db.execute(
        select(CustomerCabBooking)
        .where(CustomerCabBooking.customer_cab_booking_id == booking.customer_cab_booking_id,
               CustomerCabBooking.customer_id == customer.customer_id)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if locked is None:
        raise CabBookingError("Booking not found.")
    if locked.status == "cancelled":
        raise CabBookingError("This booking is already cancelled.")
    if locked.status not in CUSTOMER_CANCELLABLE:
        raise CabBookingError(f"A booking that is {locked.status.replace('_', ' ')} cannot be cancelled online. "
                              "Please contact support.")

    paid_row = captured_payment(db, locked)
    paid = Decimal(str(paid_row.amount)) if paid_row else Decimal(0)
    pol = refund_policy(locked, paid)
    reason = _clean(reason, 500) or "Not specified"

    previous = locked.status
    locked.status = "cancelled"
    locked.cancelled_at = _now()
    locked.cancelled_by = "customer"
    locked.cancel_reason = reason

    if paid_row is not None:
        note = f"Cancelled: {reason} · {pol['rule']} · refund ₹{pricing._num(pol['refund'])} of ₹{pricing._num(paid)}"
    else:
        note = f"Cancelled: {reason} · no payment was taken"
    add_event(db, locked, "cancelled", actor_type="customer", from_status=previous,
              to_status="cancelled", note=note, actor_name=customer.full_name)

    request = None
    if paid_row is not None:
        request = db.execute(
            select(CustomerCancellationRequest).where(
                CustomerCancellationRequest.booking_ref == locked.booking_ref,
                CustomerCancellationRequest.status.in_(_OPEN_REQUEST),
            )
        ).scalars().first()
        if request is None:
            request = CustomerCancellationRequest(
                cancellation_ref=cancellations.next_reference(db),
                customer_id=customer.customer_id, product=PRODUCT,
                booking_ref=locked.booking_ref, reason=reason, status="approved",
                refund_amount=pol["refund"],
                admin_notes=(f"Cancelled by the customer online. {pol['rule']}: "
                             f"charge ₹{pricing._num(pol['charge'])}, refund ₹{pricing._num(pol['refund'])}. "
                             "Refund not yet issued.")[:1000],
            )
            db.add(request)
        logger.warning(
            "REFUND OWED: cab %s cancelled holding captured payment %s (%s %s); policy refund %s.",
            locked.booking_ref, paid_row.customer_cab_booking_payment_id, paid_row.amount,
            paid_row.currency, pol["refund"],
        )
        customer_audit_service.log(
            db, customer, "Cab cancelled with a captured payment — refund owed", module="Payments",
            description=(f"{locked.booking_ref}: paid {paid_row.amount} {paid_row.currency}; "
                         f"policy refund {pol['refund']}. Refund not yet issued.")[:1000],
            commit=False,
        )
    db.flush()
    return {"booking": locked, "policy": pol, "request": request}


def refund_status(db: Session, booking: CustomerCabBooking) -> dict:
    """Where the money stands after a cancellation, read from the shared desk."""
    paid_row = captured_payment(db, booking) or refunded_payment(db, booking)
    req = db.execute(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.booking_ref == booking.booking_ref,
            CustomerCancellationRequest.product == PRODUCT,
        ).order_by(CustomerCancellationRequest.created_at.desc(), CustomerCancellationRequest.cancellation_id.desc())
    ).scalars().first()
    if req is None:
        code = "not_applicable"
        if booking.status == "cancelled" and paid_row is not None:
            code = "initiated"
        return {"code": code, "cancellation_ref": None, "refund_amount": None, "attempt_status": None}
    attempt = db.execute(
        select(CustomerRefundAttempt).where(CustomerRefundAttempt.cancellation_ref == req.cancellation_ref)
        .order_by(CustomerRefundAttempt.attempt_number.desc())
    ).scalars().first()
    amount = Decimal(str(req.refund_amount)) if req.refund_amount is not None else None
    code = {
        "requested": "requested",
        "approved": "initiated" if (amount is None or amount > 0) else "no_refund",
        "refund_processing": "processing",
        "refunded": "refunded",
        "rejected": "rejected",
    }.get(req.status, req.status)
    return {"code": code, "cancellation_ref": req.cancellation_ref, "cancellation_status": req.status,
            "refund_amount": pricing._num(amount) if amount is not None else None,
            "attempt_status": attempt.status if attempt else None}


# ---------------------------------------------------------------------------
# Checkout — opening a provider order. Takes no money.
# ---------------------------------------------------------------------------
def payable_amount(booking: CustomerCabBooking) -> Decimal:
    """Read from the row the server priced. No request field can reach this."""
    return Decimal(str(booking.total_amount or 0))


def start_checkout(db: Session, customer: Customer, booking: CustomerCabBooking, *, idempotency_key: str):
    """Open a provider checkout. Returns ``(payment_row, CheckoutSession)``.

    The package service's ``start_checkout``, for the cab tables: same guards in
    the same order, same three-layer protection against opening two orders, and
    the same rule that nothing here sets ``captured`` or ``confirmed``.
    """
    if booking.customer_id != customer.customer_id:
        raise CabBookingError("This booking belongs to another customer.")
    if booking.status == "cancelled":
        raise CabBookingError("This booking has been cancelled and cannot be paid for.")
    if captured_payment(db, booking) is not None:
        raise CabBookingError(f"{booking.booking_ref} has already been paid for. No further payment is needed.")
    if refunded_payment(db, booking) is not None:
        raise CabBookingError(payment_window.refunded_message(booking.booking_ref))
    if booking.status != "pending":
        raise CabBookingError(f"{booking.booking_ref} is {booking.status} and cannot be paid for online.")
    if payment_window.window_closed(booking.created_at):
        raise CabBookingError(payment_window.expired_message(booking.booking_ref))
    if _aware(booking.pickup_at) <= _now():
        raise CabBookingError(f"The pickup time for {booking.booking_ref} has passed. Please book again.")

    key = (idempotency_key or "").strip()
    if len(key) < 8:
        raise CabBookingError("A payment needs an idempotency key of at least 8 characters.")

    provider = payment_providers.get_provider_for_booking(booking.booking_ref)
    payment_providers.require_customer_access(provider, customer)

    existing = find_payment_by_idempotency_key(db, booking, key)
    if existing is not None and existing.provider_order_id:
        opener = provider
        if existing.provider and existing.provider != provider.name:
            try:
                opener = payment_providers.get_provider_named(existing.provider)
            except payment_providers.PaymentProviderError:
                raise CabBookingError(
                    f"{booking.booking_ref} has an open payment with {existing.provider}, which is not "
                    "available on this deployment. Contact support rather than paying twice."
                )
        payment_providers.require_customer_access(opener, customer)
        return existing, _session_for(existing, booking, customer, opener)

    amount = payable_amount(booking)
    if amount <= 0:
        raise CabBookingError(f"{booking.booking_ref} has no amount to pay. Contact support rather than paying zero.")
    currency = (booking.currency or payment_providers.INR).upper()
    amount_minor = payment_providers.to_minor(amount, currency)

    payment = existing
    if payment is None:
        payment = CustomerCabBookingPayment(
            cab_booking_id=booking.customer_cab_booking_id, method="gateway",
            status=CustomerPaymentStatus.PENDING.value, amount=amount, currency=currency,
            provider=provider.name, idempotency_key=key,
        )
        db.add(payment)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            won = find_payment_by_idempotency_key(db, booking, key)
            if won is not None and won.provider_order_id:
                return won, _session_for(won, booking, customer, provider)
            raise

    session = provider.create_checkout(
        amount_minor=amount_minor, currency=currency, reference=booking.booking_ref,
        idempotency_key=key, may_exist=existing is not None,
        customer={"name": customer.full_name, "email": customer.email, "contact": customer.mobile},
        notes={"booking_ref": booking.booking_ref, "product": "cab", "customer_id": customer.customer_id},
    )
    if session.amount_minor != amount_minor or (session.currency or "").upper() != currency:
        raise CabBookingError(
            "The payment provider opened an order for a different amount than "
            f"{booking.booking_ref} is for. Nothing has been charged."
        )

    payment.provider = session.provider
    payment.provider_order_id = session.order_id
    payment.provider_status = "created"
    db.flush()
    return payment, payment_providers.CheckoutSession(
        order_id=session.order_id, amount_minor=session.amount_minor, currency=session.currency,
        publishable_key=session.publishable_key, provider=session.provider,
        redirect_url=session.redirect_url,
        options={**dict(session.options), **_checkout_options(booking, customer)},
    )


def _session_for(payment, booking, customer, provider):
    return payment_providers.CheckoutSession(
        order_id=payment.provider_order_id,
        amount_minor=payment_providers.to_minor(Decimal(str(payment.amount)), payment.currency),
        currency=payment.currency, publishable_key=provider.publishable_key, provider=provider.name,
        redirect_url=payment_providers.resume_redirect(provider, payment.provider_order_id),
        options=_checkout_options(booking, customer),
    )


def _checkout_options(booking: CustomerCabBooking, customer: Customer) -> dict:
    return {
        "name": "JackPots World Tours & Travels",
        "description": f"Cab {booking.model_name} - {booking.booking_ref}",
        "prefill": {"name": customer.full_name, "email": customer.email, "contact": customer.mobile},
    }


# ---------------------------------------------------------------------------
# What the customer sees
# ---------------------------------------------------------------------------
def _money(v) -> int | float:
    return pricing._num(Decimal(str(v or 0)))


def payment_summary(booking: CustomerCabBooking) -> dict | None:
    rows = list(booking.payments or [])
    if not rows:
        return None
    captured = [p for p in rows if p.status == CustomerPaymentStatus.CAPTURED.value]
    p = captured[-1] if captured else rows[-1]
    return {"status": p.status, "amount": _money(p.amount), "currency": p.currency,
            "provider": p.provider, "paid_at": p.paid_at}


#: Internal tripjack_booking_status -> a short, customer-safe phrase. Never
#: the raw internal name (never "creating", "booking_created", a lease token,
#: or anything attempt/vendor-identifier shaped) — just enough to explain
#: where things stand. Anything not listed (a transient or terminal-failure
#: state the customer should never need to act on) falls back to "processing".
_TJ_CUSTOMER_STATUS = {
    None: "awaiting supplier confirmation",
    "not_started": "awaiting supplier confirmation",
    "creation_failed": "awaiting supplier confirmation",
    "booking_creation_unknown": "awaiting supplier confirmation",
    "creating": "processing",
    "booking_created": "processing",
    "price_increase_pending_consent": "processing",
    "payment_pending": "processing",
    "paying": "processing",
    "payment_failed": "processing",
    "payment_unknown": "processing",
    #: Supplier payment succeeded but a human has not yet verified it with
    #: TripJack directly — distinct from ``paid`` below. Neither of these
    #: two phrases claims the RIDE itself is confirmed/assigned: nothing in
    #: this lifecycle (mock or real) ever establishes that — see the Phase 3
    #: audit. ``paid`` means only that a human verified the SUPPLIER
    #: PAYMENT; it is never worded as a booking/ride confirmation.
    "payment_awaiting_manual_verification": "Supplier payment received – verification pending",
    "paid": "Supplier payment verified",
    "failed_permanent": "unable to confirm — contact support",
}


def _tripjack_customer_status(booking: CustomerCabBooking) -> dict | None:
    """Only for a TripJack-sourced booking — never a fleet one. Carries no
    internal attempt detail, lease token, vendor identifier or vendor
    payload — see ``_TJ_CUSTOMER_STATUS``. ``demo`` is true only when the
    vendor side ran against the mock supplier, never a real TripJack call,
    so a demo confirmation is never shown as a real one."""
    if getattr(booking, "source_supplier", None) != "tripjack":
        return None
    from app.services import cab_supplier_service as cab_supplier  # noqa: PLC0415 - import cycle

    status = getattr(booking, "tripjack_booking_status", None)
    return {
        "status": _TJ_CUSTOMER_STATUS.get(status, "processing"),
        "demo": cab_supplier.active_provider() == cab_supplier.MOCK,
    }


def to_customer_dict(db: Session, booking: CustomerCabBooking, *, detail: bool = False) -> dict:
    """A booking as its owner may see it. Supplier ids, internal notes and
    other customers never appear; a driver appears only once assigned."""
    out = {
        "booking_ref": booking.booking_ref, "status": booking.status, "product": PRODUCT,
        "supplier_status": _tripjack_customer_status(booking),
        "trip_type": booking.trip_type,
        "pickup": {"code": booking.pickup_code, "name": booking.pickup_name, "address": booking.pickup_address},
        "drop": ({"code": booking.drop_code, "name": booking.drop_name, "address": booking.drop_address}
                 if booking.drop_name else None),
        "airport_direction": booking.airport_direction,
        "pickup_at": booking.pickup_at, "return_date": booking.return_date,
        "rental_package_code": booking.rental_package_code, "passengers": booking.passengers,
        "car": {"model_code": booking.model_code, "model_name": booking.model_name,
                "category": booking.category, "seats": booking.seats},
        "fare": {
            "distance_km": _money(booking.distance_km),
            "billable_km": _money(booking.billable_km) if booking.billable_km is not None else None,
            "duration_min": booking.duration_min,
            "base_fare": _money(booking.base_fare), "km_charge": _money(booking.km_charge),
            "driver_allowance": _money(booking.driver_allowance), "night_charge": _money(booking.night_charge),
            "toll_charge": _money(booking.toll_charge), "airport_fee": _money(booking.airport_fee),
            "subtotal": _money(booking.subtotal), "gst_pct": _money(booking.gst_pct), "gst": _money(booking.gst),
            "discount": _money(booking.discount), "total": _money(booking.total_amount),
            "currency": booking.currency, "coupon_code": booking.coupon_code,
        },
        "payment": payment_summary(booking),
        "can_cancel": booking.status in CUSTOMER_CANCELLABLE,
        "created_at": booking.created_at, "confirmed_at": booking.confirmed_at,
        "cancelled_at": booking.cancelled_at,
    }
    if not detail:
        return out
    driver = vehicle = None
    if booking.driver_id and booking.status in ("driver_assigned", "on_trip"):
        d = db.get(CustomerCabDriver, booking.driver_id)
        if d is not None:
            driver = {"name": d.full_name, "phone": d.phone,
                      "rating": float(d.rating) if d.rating is not None else None}
    if booking.vehicle_id and booking.status in ("driver_assigned", "on_trip"):
        v = db.get(CustomerCabVehicle, booking.vehicle_id)
        if v is not None:
            vehicle = {"registration_no": v.registration_no, "colour": v.colour}
    out.update({
        "contact": {"name": booking.contact_name, "phone": booking.contact_phone, "email": booking.contact_email},
        "notes": booking.notes,
        "fare_breakdown": booking.fare_breakdown,
        "cancellation_policy": booking.cancellation_policy,
        "cancellation": ({"by": booking.cancelled_by, "reason": booking.cancel_reason, "at": booking.cancelled_at}
                         if booking.status == "cancelled" else None),
        "refund": refund_status(db, booking),
        "driver": driver, "vehicle": vehicle,
        "timeline": [
            {"event_type": e.event_type, "from_status": e.from_status, "to_status": e.to_status,
             "note": e.note, "actor_type": e.actor_type, "at": e.created_at}
            for e in (booking.events or []) if e.visible_to_customer
        ],
    })
    return out
