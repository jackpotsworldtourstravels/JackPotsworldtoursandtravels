"""Customer cab bookings — ``/api/customer/cabs/*`` and ``/cab-bookings/*`` (Stage 2).

    GET  /api/customer/cabs/locations            pickup/drop places (server gazetteer)
    GET  /api/customer/cabs/options              trip types, rental packages, policy
    POST /api/customer/cabs/search               every car that fits, priced
    POST /api/customer/cabs/quote                one car, full breakdown (+ coupon)
    POST /api/customer/cabs/coupons/validate     a coupon against a server fare
    GET  /api/customer/cabs/coupons              live cab offers
    POST /api/customer/cab-bookings              the booking (JPC######)
    GET  /api/customer/cab-bookings              My Bookings — cabs
    GET  /api/customer/cab-bookings/{ref}        detail, timeline, refund status
    GET  /api/customer/cab-bookings/{ref}/cancellation-quote
    POST /api/customer/cab-bookings/{ref}/cancel
    POST /api/customer/cab-bookings/{ref}/checkout          open a provider order
    POST /api/customer/cab-bookings/{ref}/reconcile         verify with the provider
    POST /api/customer/cab-bookings/{ref}/resend-confirmation

THE REGISTRY GATES NEW BUSINESS ONLY. Search, quote, coupon checks and creating
a booking depend on ``require_service_available("cabs")`` (disabled -> 403,
maintenance -> 503). Reading, cancelling and paying for a booking the customer
ALREADY holds never do: switching the service off must not strand a booking.

OWNERSHIP. Every ``/cab-bookings/{ref}`` route resolves the booking through
``get_owned``; another customer's reference is a 404, never a 403, so the API
cannot be used to test whether a reference exists.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.auth.rate_limit import limiter
from app.database.session import get_db
from app.models_customer import Customer, CustomerPaymentStatus
from app.schemas.customer_cab_booking import (
    CabBookingCreate,
    CabCancelRequest,
    CabCheckoutRequest,
    CabCheckoutResponse,
    CabCouponValidateRequest,
    CabQuoteRequest,
    CabReconcileRequest,
    CabReconcileResponse,
    CabTripCriteria,
    TripJackBookingCreate,
    TripJackQuoteRequest,
    tripjack_quote_criteria,
)
from app.services import activity_service, booking_confirmation_service, customer_audit_service
from app.services import cab_supplier_service as cab_supplier
from app.services import customer_account_service as acct
from app.services import customer_cab_booking_service as bookings
from app.services import customer_cab_pricing_service as pricing
from app.services import payment_verification_cab_service as verify_cab
from app.services import payment_verification_service
from app.services import payments as payment_providers
from app.services import service_registry_service as registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/customer", tags=["customer-cab-bookings"])
_cabs_open = [Depends(registry.require_service_available("cabs"))]


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _owned_or_404(db: Session, customer: Customer, booking_ref: str):
    booking = bookings.get_owned(db, customer, booking_ref)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    return booking


# ---------------------------------------------------------------------------
# Search and pricing (public)
# ---------------------------------------------------------------------------
@router.get("/cabs/locations", dependencies=_cabs_open, summary="Cab pickup and drop places")
@limiter.limit("120/minute")
def cab_locations(
    request: Request,
    q: str | None = Query(None, max_length=80),
    kind: str | None = Query(None, pattern=r"^(city|airport|station|area|landmark)$"),
    limit: int = Query(50, ge=1, le=100),
):
    return pricing.search_locations(q, kind=kind, limit=limit)


@router.get("/cabs/options", dependencies=_cabs_open, summary="Cab trip types, rental packages and policy")
@limiter.limit("120/minute")
def cab_options(request: Request, db: Session = Depends(get_db)):
    try:
        return pricing.options(db)
    except pricing.CabPricingError as exc:
        raise _bad(exc) from exc


@router.post("/cabs/search", dependencies=_cabs_open, summary="Search cabs",
             description="Public. Every active car that seats the party, priced from the database rate card.")
@limiter.limit("60/minute")
def cab_search(request: Request, payload: CabTripCriteria, db: Session = Depends(get_db)):
    try:
        return pricing.search(db, payload.model_dump())
    except pricing.CabPricingError as exc:
        raise _bad(exc) from exc


def _quote_body(priced: dict) -> dict:
    return {
        "trip": pricing.trip_json(priced["trip"]),
        "car": pricing.model_json(priced["model"]),
        "fare": pricing.fare_json(priced["fare"]),
        "coupon_error": priced["coupon_error"],
        "inclusions": priced["inclusions"], "exclusions": priced["exclusions"],
        "cancellation_policy": priced["policy"],
    }


@router.post("/cabs/quote", dependencies=_cabs_open, summary="Price one cab",
             description="Public. The full fare breakdown for one car. The request carries no prices.")
@limiter.limit("60/minute")
def cab_quote(request: Request, payload: CabQuoteRequest, db: Session = Depends(get_db)):
    data = payload.model_dump()
    try:
        priced = pricing.price_trip(db, data, data["model_code"], data.get("coupon_code"))
    except pricing.CabPricingError as exc:
        raise _bad(exc) from exc
    return _quote_body(priced)


@router.post("/cabs/coupons/validate", dependencies=_cabs_open, summary="Check a coupon for a cab",
             description="Public. 200 with valid=false and the reason when the coupon does not apply.")
@limiter.limit("30/minute")
def cab_validate_coupon(request: Request, payload: CabCouponValidateRequest, db: Session = Depends(get_db)):
    data = payload.model_dump()
    try:
        priced = pricing.price_trip(db, data, data["model_code"], data["coupon_code"])
    except pricing.CabPricingError as exc:
        raise _bad(exc) from exc
    fare = priced["fare"]
    if priced["coupon_error"]:
        return {"valid": False, "code": data["coupon_code"].strip().upper(), "discount": 0,
                "message": priced["coupon_error"], "fare": pricing.fare_json(fare)}
    return {"valid": True, "code": fare["coupon_code"], "discount": pricing._num(fare["discount"]),
            "message": f"{fare['coupon_code']} applied — you save ₹{pricing._num(fare['discount']):,}.",
            "fare": pricing.fare_json(fare)}


@router.get("/cabs/coupons", summary="Live cab offers")
@limiter.limit("120/minute")
def cab_coupons(
    request: Request,
    trip_type: str | None = Query(None, pattern=r"^(oneway|round|rental|airport)$"),
    db: Session = Depends(get_db),
):
    return pricing.available_coupons(db, trip_type)


# ---------------------------------------------------------------------------
# TripJack — the second cab supplier. A customer picks ONE supplier's cards;
# this never merges TripJack's with the fleet's own (see cab_supplier_service.
# py). Booking CREATION writes only the customer's own `pending` JPC row —
# the vendor itself is booked later, by an admin action, through the state
# machine in tripjack_cab_booking_lifecycle.py, never from here.
# ---------------------------------------------------------------------------
def _tripjack_or_503():
    if not cab_supplier.tripjack_enabled():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="The TripJack cab supplier is not enabled on this deployment.")


_tripjack_open = [Depends(registry.require_service_available("cabs")), Depends(_tripjack_or_503)]


@router.get("/cabs/tripjack/locations", dependencies=_tripjack_open, summary="TripJack place search")
@limiter.limit("60/minute")
def tripjack_locations(request: Request, q: str = Query(..., min_length=2, max_length=120)):
    try:
        return cab_supplier.search_locations(q)
    except cab_supplier.CabSupplierError as exc:
        raise _bad(exc) from exc


@router.post("/cabs/tripjack/quotes", dependencies=_tripjack_open, summary="TripJack cab plans and pricing",
             description="Public. Vendor-priced plans for a trip between two Google-Places locations.")
@limiter.limit("30/minute")
def tripjack_quotes(request: Request, payload: TripJackQuoteRequest):
    try:
        criteria = tripjack_quote_criteria(payload.model_dump())
        return cab_supplier.search(criteria)
    except cab_supplier.CabSupplierError as exc:
        raise _bad(exc) from exc


@router.post("/cab-bookings/tripjack", dependencies=_tripjack_open, status_code=status.HTTP_201_CREATED,
             summary="Create a TripJack-sourced cab booking",
             description=("Requires a customer session. Re-matches the chosen quote against a fresh TripJack "
                          "quotes call, snapshots the vendor's fare, and writes a `pending` JPC booking — "
                          "the same HDFC checkout as a fleet booking follows. Sending the same "
                          "`idempotency_key` again returns the same booking."))
@limiter.limit("20/minute")
def create_tripjack_cab_booking(
    request: Request,
    payload: TripJackBookingCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        booking, created = bookings.create_tripjack_booking(db, customer, payload.model_dump())
    except (bookings.CabBookingError, cab_supplier.CabSupplierError) as exc:
        db.rollback()
        raise _bad(exc) from exc
    if created:
        customer_audit_service.log(
            db, customer, "Cab booking created (TripJack)", module="Bookings",
            description=f"{booking.booking_ref} — {booking.model_name}, {booking.trip_type}",
            meta=activity_service.request_context(request), commit=False,
        )
        acct.notify(
            db, customer.customer_id, "booking_created",
            title="Cab booking recorded",
            message=f"Your {booking.model_name} cab ({booking.booking_ref}) has been recorded. "
                    "Complete the payment to confirm it.",
            related_ref=booking.booking_ref,
        )
    db.commit()
    db.refresh(booking)
    return bookings.to_customer_dict(db, booking, detail=True)


# ---------------------------------------------------------------------------
# Bookings (signed in, owner only)
# ---------------------------------------------------------------------------
@router.post("/cab-bookings", dependencies=_cabs_open, status_code=status.HTTP_201_CREATED,
             summary="Create a cab booking",
             description=("Requires a customer session. Re-prices the trip server-side, snapshots the fare "
                          "and the cancellation policy, and writes a `pending` JPC booking. Sending the same "
                          "`idempotency_key` again returns the same booking."))
@limiter.limit("20/minute")
def create_cab_booking(
    request: Request,
    payload: CabBookingCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    try:
        booking, created = bookings.create_booking(db, customer, payload.model_dump())
    except bookings.CabBookingError as exc:
        db.rollback()
        raise _bad(exc) from exc
    # Only the request that actually wrote the booking audits and notifies: a
    # replay, or the loser of a same-key race, gets the booking back silently.
    if created:
        customer_audit_service.log(
            db, customer, "Cab booking created", module="Bookings",
            description=f"{booking.booking_ref} — {booking.model_name}, {booking.trip_type}",
            meta=activity_service.request_context(request), commit=False,
        )
        acct.notify(
            db, customer.customer_id, "booking_created",
            title="Cab booking recorded",
            message=f"Your {booking.model_name} cab ({booking.booking_ref}) has been recorded. "
                    "Complete the payment to confirm it.",
            related_ref=booking.booking_ref,
        )
    db.commit()
    db.refresh(booking)
    return bookings.to_customer_dict(db, booking, detail=True)


@router.get("/cab-bookings", summary="My cab bookings")
def list_cab_bookings(db: Session = Depends(get_db), customer: Customer = Depends(get_current_customer)):
    return [bookings.to_customer_dict(db, b) for b in bookings.list_for_customer(db, customer)]


@router.get("/cab-bookings/{booking_ref}", summary="One cab booking",
            responses={404: {"description": "No such booking for this customer."}})
def get_cab_booking(booking_ref: str, db: Session = Depends(get_db),
                    customer: Customer = Depends(get_current_customer)):
    return bookings.to_customer_dict(db, _owned_or_404(db, customer, booking_ref), detail=True)


@router.get("/cab-bookings/{booking_ref}/cancellation-quote",
            summary="What cancelling now would charge and refund")
def cab_cancellation_quote(booking_ref: str, db: Session = Depends(get_db),
                           customer: Customer = Depends(get_current_customer)):
    return bookings.cancellation_quote(db, _owned_or_404(db, customer, booking_ref))


@router.post("/cab-bookings/{booking_ref}/cancel", summary="Cancel a cab booking",
             description=("Requires a customer session. Allowed while the booking is pending, confirmed or "
                          "driver_assigned. With a captured payment, the refund the snapshotted policy allows "
                          "is handed to the shared cancellation desk (product `cab`); no money moves here."))
def cancel_cab_booking(
    request: Request,
    booking_ref: str,
    payload: CabCancelRequest | None = None,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = _owned_or_404(db, customer, booking_ref)
    try:
        result = bookings.cancel(db, customer, booking, payload.reason if payload else None)
    except bookings.CabBookingError as exc:
        db.rollback()
        raise _bad(exc) from exc
    booking = result["booking"]
    customer_audit_service.log(
        db, customer, "Cab booking cancelled", module="Bookings",
        description=booking.booking_ref, meta=activity_service.request_context(request), commit=False,
    )
    acct.notify(
        db, customer.customer_id, "booking_cancelled", title="Cab booking cancelled",
        message=f"{booking.booking_ref} has been cancelled."
                + (f" Refund due: ₹{pricing._num(result['policy']['refund']):,}." if result["request"] else ""),
        related_ref=booking.booking_ref,
    )
    db.commit()
    db.refresh(booking)
    return bookings.to_customer_dict(db, booking, detail=True)


@router.post("/cab-bookings/{booking_ref}/checkout", response_model=CabCheckoutResponse,
             status_code=status.HTTP_201_CREATED, summary="Open a payment checkout for a cab booking",
             description=("Requires a customer session and ownership. Takes no money: opens a provider order "
                          "for the amount on the booking row. Only the verified webhook or reconcile path may "
                          "capture the payment or confirm the booking."),
             responses={400: {"description": "Cancelled, paid, expired, or a bad key."},
                        404: {"description": "No such booking for this customer."},
                        503: {"description": "No payment provider is configured, or it is unreachable."}})
def start_cab_checkout(
    request: Request,
    booking_ref: str,
    payload: CabCheckoutRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = _owned_or_404(db, customer, booking_ref)
    try:
        payment, session = bookings.start_checkout(db, customer, booking, idempotency_key=payload.idempotency_key)
    except payment_providers.PaymentNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.customer_message) from exc
    except payment_providers.PaymentProviderError as exc:
        logger.warning("Checkout could not be opened for %s: %s", booking.booking_ref, exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.customer_message) from exc
    except bookings.CabBookingError as exc:
        db.rollback()
        raise _bad(exc) from exc

    customer_audit_service.log(
        db, customer, "Payment checkout opened", module="Bookings",
        description=(f"{booking.booking_ref} via {session.provider} order {session.order_id} "
                     f"for {payment.currency} {payment.amount}"),
        meta=activity_service.request_context(request), commit=False,
    )
    db.commit()
    return CabCheckoutResponse(
        provider=session.provider, order_id=session.order_id, amount=session.amount_minor,
        currency=session.currency, key_id=session.publishable_key, booking_ref=booking.booking_ref,
        options=dict(session.options), redirect_url=session.redirect_url,
        payment_status=CustomerPaymentStatus.PENDING.value,
    )


@router.post("/cab-bookings/{booking_ref}/reconcile", response_model=CabReconcileResponse,
             summary="Ask the provider where this cab booking's payment stands",
             description="The webhook's own verifier, on demand. Reads no status or amount from the request.")
@limiter.limit("60/minute")
def reconcile_cab_payment(
    request: Request,
    booking_ref: str,
    payload: CabReconcileRequest,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = _owned_or_404(db, customer, booking_ref)
    payment = bookings.reconcilable_payment(db, booking)
    if payment is None:
        return CabReconcileResponse(booking_ref=booking.booking_ref, booking_status=booking.status,
                                    payment_status=None, captured=False, code="no_payment", retryable=False)

    result = verify_cab.verify_and_capture(db, payment.customer_cab_booking_payment_id)
    if result.captured_now or result.booking_confirmed_now:
        customer_audit_service.log(
            db, customer, "Payment reconciled", module="Bookings",
            description=(f"{booking.booking_ref}: {result.code} (payment {payment.customer_cab_booking_payment_id}, "
                         f"captured={result.captured_now}, confirmed={result.booking_confirmed_now})"),
            meta=activity_service.request_context(request), commit=False,
        )
    db.commit()
    db.refresh(booking)
    db.refresh(payment)
    return CabReconcileResponse(
        booking_ref=booking.booking_ref, booking_status=booking.status, payment_status=payment.status,
        captured=result.captured_now, code=result.code,
        retryable=result.disposition == payment_verification_service.RETRYABLE,
        amount=float(payment.amount) if payment.amount is not None else None, currency=payment.currency,
        gateway_order_id=(payment.provider_order_id
                          if payment.status == CustomerPaymentStatus.CAPTURED.value else None),
    )


@router.post("/cab-bookings/{booking_ref}/resend-confirmation",
             summary="Resend my cab booking confirmation (email/SMS)",
             responses={404: {"description": "Booking not found."},
                        409: {"description": "Booking is not confirmed."}})
@limiter.limit("5/hour")
def resend_cab_confirmation(
    request: Request,
    booking_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    booking = _owned_or_404(db, customer, booking_ref)
    if booking.status not in ("confirmed", "driver_assigned", "on_trip", "completed"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This booking is not confirmed yet, so there is no confirmation to resend.")
    rows = booking_confirmation_service.resend(db, booking, "cab")
    customer_audit_service.log(
        db, customer, "Booking confirmation resend requested", module="Bookings",
        description=f"{booking.booking_ref} confirmation re-queued ({len(rows)} channel(s))",
        meta=activity_service.request_context(request), commit=False,
    )
    db.commit()
    return {"booking_ref": booking.booking_ref, "queued": len(rows), "channels": sorted({r.channel for r in rows})}
