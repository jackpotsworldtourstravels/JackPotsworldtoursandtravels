"""The authoritative payment path for HOTEL bookings.

WHY THIS IS A SEPARATE MODULE AND NOT A PARAMETER
``payment_verification_service`` is the same logic for packages, and it was
proved end to end against a live provider before this file existed. Generalising
it to serve both products would have been the tidier answer, and it is probably
the right answer eventually -- but it would mean editing the one module in this
codebase that decides money arrived, while packages are going into production.
A mistake there takes both products down. This file leaves that one alone.

WHAT IS SHARED AND WHAT IS NOT
Everything genuinely model-agnostic is IMPORTED rather than copied: the
``Verification`` result, the dispositions, ``_record_remote`` (which touches only
columns every payment table has) and ``_audit`` (which needs nothing but
``booking.customer_id``). What is written out again here is only what names a
flight model or a flight column.

THE TWO COPIES MUST NOT DRIFT. The rules below -- only a verified provider read
may capture, only an exact amount may confirm, slow is never failed -- are the
same rules written twice. A change to one is a bug in the other until it is made
there too.
"""

from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerHotelBooking,
    CustomerHotelBookingPayment,
    CustomerBookingStatus,
    CustomerPaymentStatus,
)
from app.services import booking_confirmation_service
from app.services import customer_account_service as account_service
from app.services import customer_hotel_inventory_service as inventory
from app.services import payments as payment_providers

# The model-agnostic half. Imported, not copied -- importing changes nothing in
# the package path, which is the whole point of this module existing.
from app.services.payment_verification_service import (
    DONE,
    REJECTED,
    RETRYABLE,
    Verification,
    _audit,
    _record_remote,
    _v,
)

logger = logging.getLogger(__name__)

__all__ = ["verify_and_capture", "confirm_booking"]


def _remote_for(provider, payment):
    """The provider's current view of this payment.

    Asked by payment id first: it is the most specific handle we hold, and for
    the ordinary single-attempt payment it is exactly right.

    But a payment id is not stable. One order accepts several attempts, and when
    a declined card is followed by a successful one the provider points at the
    newer payment -- at which point the id we recorded stops resolving and the
    lookup 404s. That is not "the provider is unreachable", which is how it used
    to read; it is "ask about the order instead". The order id is the stable
    identity and every caller checks it before believing anything.

    A timeout is re-raised untouched. Slow is not missing, and retrying it
    against a different endpoint would turn a transient delay into a second
    round trip on every poll.
    """
    if payment.provider_payment_id:
        try:
            return provider.fetch_payment(payment.provider_payment_id)
        except payment_providers.PaymentTimeout:
            raise
        except payment_providers.PaymentProviderError:
            if not payment.provider_order_id:
                raise
            logger.info(
                "Provider no longer resolves payment %s; asking about order %s.",
                payment.provider_payment_id, payment.provider_order_id,
            )
    return provider.fetch_order(payment.provider_order_id)


def verify_and_capture(
    db: Session,
    payment_id: int,
    *,
    provider_name: str | None = None,
) -> Verification:
    """The authoritative path for a hotel payment. Safe to call concurrently.

    ``payment_id`` is OUR primary key, never a provider identifier -- the caller
    has already resolved which local row an event concerns, and re-resolving it
    from provider data here would give the payload a second chance to point us at
    a different row.
    """
    # ---- the row lock ----------------------------------------------------
    # populate_existing=True is not optional. Without it SQLAlchemy returns the
    # instance already in this session's identity map -- the pre-lock values --
    # and the "is it already captured?" check below reads a stale status while
    # holding a lock that says it did not.
    payment = db.execute(
        select(CustomerHotelBookingPayment)
        .where(CustomerHotelBookingPayment.customer_hotel_booking_payment_id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if payment is None:
        return _v(REJECTED, "unknown_payment", f"No local hotel payment {payment_id}.")

    # ---- already done? ---------------------------------------------------
    # Checked FIRST, under the lock, before any network call. This is what makes
    # six concurrent deliveries cost one provider round trip rather than six.
    if payment.status == CustomerPaymentStatus.CAPTURED.value:
        return _v(
            DONE, "already_captured", "Already captured; nothing to do.",
            status=payment.status, captured_now=False,
        )
    if payment.status == CustomerPaymentStatus.REFUNDED.value:
        return _v(
            DONE, "already_refunded", "Already refunded; not re-capturing.",
            status=payment.status,
        )

    booking = db.get(CustomerHotelBooking, payment.hotel_booking_id)
    if booking is None:
        return _v(
            REJECTED, "orphan_payment",
            f"Payment {payment_id} has no booking {payment.hotel_booking_id}.",
            status=payment.status,
        )

    # ---- what we believe, computed from our own rows ---------------------
    expected_currency = (booking.currency or payment_providers.INR).upper()
    if expected_currency != payment_providers.INR:
        return _v(
            REJECTED, "currency_not_inr",
            f"{booking.booking_ref} is denominated in {expected_currency}, not INR.",
            status=payment.status,
        )
    try:
        expected_minor = payment_providers.to_minor(
            Decimal(str(booking.total_amount or 0)), expected_currency
        )
    except payment_providers.PaymentProviderError as exc:
        return _v(
            REJECTED, "unusable_booking_amount",
            f"{booking.booking_ref}: {exc}", status=payment.status,
        )
    if expected_minor <= 0:
        return _v(
            REJECTED, "zero_booking_amount",
            f"{booking.booking_ref} has nothing to pay.", status=payment.status,
        )

    # ---- ask the provider ------------------------------------------------
    try:
        provider = payment_providers.get_provider_named(
            provider_name or payment.provider or ""
        )
    except payment_providers.PaymentProviderError as exc:
        # Retryable rather than rejected: reconfiguring is a deployment fix, and
        # the payment is not wrong.
        return _v(
            RETRYABLE, "provider_unavailable",
            f"Provider {payment.provider!r} is not available: {exc}",
            status=payment.status,
        )

    if not (payment.provider_payment_id or payment.provider_order_id):
        return _v(
            DONE, "no_provider_reference",
            "No provider payment or order recorded yet; nothing to verify.",
            status=payment.status,
        )

    try:
        remote = _remote_for(provider, payment)
    except payment_providers.PaymentTimeout as exc:
        # THE MOST IMPORTANT BRANCH IN THIS FILE.
        # Slow is not failed. Nothing is written; the event stays deferred.
        logger.warning(
            "Hotel verification timed out for payment %s: %s", payment_id, exc
        )
        return _v(
            RETRYABLE, "provider_timeout",
            "The provider did not answer in time; will retry.",
            status=payment.status,
        )
    except payment_providers.PaymentProviderError as exc:
        logger.warning(
            "Hotel verification could not reach the provider for %s: %s",
            payment_id, exc,
        )
        return _v(
            RETRYABLE, "provider_error",
            "The provider could not be reached; will retry.",
            status=payment.status,
        )

    # ---- the comparisons -------------------------------------------------
    # Order first: it is the strongest link between a provider payment and one of
    # our bookings, and a mismatch here means the rest is about someone else.
    if payment.provider_order_id and remote.provider_order_id \
            and remote.provider_order_id != payment.provider_order_id:
        return _reject(
            db, payment, booking, "order_mismatch",
            f"Provider reports order {remote.provider_order_id!r}; "
            f"we opened {payment.provider_order_id!r}.",
        )

    if payment.provider_payment_id and remote.provider_payment_id \
            and remote.provider_payment_id != payment.provider_payment_id:
        # A DIFFERENT ATTEMPT ON THE SAME ORDER IS NOT A MISMATCH.
        # It is what a declined card followed by a successful retry looks like.
        # The order check immediately above has already established that this is
        # our order; without that corroboration a differing payment id is still
        # somebody else's payment and is still refused.
        if not (
            payment.provider_order_id
            and remote.provider_order_id
            and remote.provider_order_id == payment.provider_order_id
        ):
            return _reject(
                db, payment, booking, "payment_id_mismatch",
                f"Provider reports payment {remote.provider_payment_id!r}; "
                f"we recorded {payment.provider_payment_id!r}.",
            )
        logger.info(
            "Provider reports a later attempt for %s: %s supersedes %s on order %s.",
            payment_id, remote.provider_payment_id,
            payment.provider_payment_id, payment.provider_order_id,
        )

    remote_currency = (remote.currency or "").upper()
    if remote_currency and remote_currency != expected_currency:
        return _reject(
            db, payment, booking, "currency_mismatch",
            f"Provider reports {remote_currency}; {booking.booking_ref} is "
            f"{expected_currency}.",
        )

    # ---- what the provider says the payment IS ---------------------------
    if remote.status == payment_providers.FAILED:
        # The provider itself says it failed. This is the only thing that may
        # make a payment failed, and it is applied forward-only.
        return _apply_non_capture(db, payment, remote, "provider_failed")

    if remote.status in (payment_providers.PENDING, payment_providers.PROCESSING):
        # Still in flight. NOT a failure and NOT a rejection -- the customer may
        # be halfway through approving it in their UPI app.
        _record_remote(payment, remote)
        db.flush()
        return _v(
            RETRYABLE, "not_yet_paid",
            f"Provider reports {remote.provider_status!r}; still in progress.",
            status=payment.status,
        )

    if remote.status == payment_providers.REFUNDED:
        # MONEY THAT MOVED AND CAME BACK. Terminal, and not a capture.
        # Checked against the booking's own figures first: a refund we describe
        # on the row is a claim about this booking's money, and a claim about
        # the wrong amount or currency is worth no more here than it would be on
        # the way in.
        if remote.amount_minor is not None and int(remote.amount_minor) != expected_minor:
            return _reject(
                db, payment, booking, "amount_mismatch",
                f"Provider reports a refund of {remote.amount_minor} minor units; "
                f"{booking.booking_ref} is {expected_minor}.",
            )
        _record_remote(payment, remote)
        # Forward-only, like every other status move here. is_forward already
        # allows failed -> refunded, which is the case this exists for.
        if payment_providers.is_forward(payment.status, payment_providers.REFUNDED):
            payment.status = payment_providers.REFUNDED
        db.flush()
        return _v(
            DONE, "refunded_at_provider",
            f"Provider reports this payment was refunded; "
            f"{booking.booking_ref} was not paid for.",
            status=payment.status,
        )

    if remote.status not in (payment_providers.AUTHORIZED, payment_providers.CAPTURED):
        _record_remote(payment, remote)
        db.flush()
        return _v(
            RETRYABLE, "unexpected_provider_status",
            f"Provider reports {remote.provider_status!r}; not capturable.",
            status=payment.status,
        )

    # ---- the amount, last, because it is the one that decides ------------
    if remote.amount_minor is None:
        return _v(
            RETRYABLE, "provider_amount_missing",
            "The provider did not report an amount; will retry.",
            status=payment.status,
        )
    if int(remote.amount_minor) != expected_minor:
        return _reject(
            db, payment, booking, "amount_mismatch",
            f"Provider reports {remote.amount_minor} minor units; "
            f"{booking.booking_ref} is {expected_minor}.",
        )

    # ---- ownership -------------------------------------------------------
    # Everything above was about matching the PROVIDER's view; this is the one
    # check that is purely about ours.
    if payment.hotel_booking_id != booking.customer_hotel_booking_id:
        return _reject(
            db, payment, booking, "ownership_mismatch",
            "The payment row does not belong to the booking it was verified against.",
        )

    # ---- everything agrees -----------------------------------------------
    _record_remote(payment, remote)

    if remote.status == payment_providers.CAPTURED:
        # RECONCILE, DO NOT CAPTURE AGAIN. Razorpay auto-captures by default and
        # refuses a second capture with "the order is already paid".
        return _capture_locally(db, payment, booking, remote, "reconciled")

    # AUTHORIZED and every check passed. An authorised payment that is never
    # captured is auto-refunded by Razorpay after five days, so a late-authorised
    # payment would silently give the money back and leave the traveller with
    # nothing.
    try:
        captured = provider.capture(
            provider_payment_id=payment.provider_payment_id or "",
            amount_minor=expected_minor,        # OUR figure, not the provider's
            currency=expected_currency,
        )
    except payment_providers.PaymentTimeout as exc:
        logger.warning("Hotel capture timed out for payment %s: %s", payment_id, exc)
        db.flush()
        return _v(
            RETRYABLE, "capture_timeout",
            "The capture call timed out; will retry.", status=payment.status,
        )
    except payment_providers.PaymentProviderError as exc:
        logger.warning("Hotel capture refused for payment %s: %s", payment_id, exc)
        db.flush()
        return _v(
            RETRYABLE, "capture_refused",
            f"The provider refused the capture: {exc}", status=payment.status,
        )

    if captured.status != payment_providers.CAPTURED:
        db.flush()
        return _v(
            RETRYABLE, "capture_not_confirmed",
            f"Capture returned {captured.provider_status!r}, not captured.",
            status=payment.status,
        )

    _record_remote(payment, captured)
    return _capture_locally(db, payment, booking, captured, "captured")


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------
def _capture_locally(db: Session, payment, booking, remote, code: str) -> Verification:
    """The one write in this module that may set ``captured``."""
    payment.status = CustomerPaymentStatus.CAPTURED.value
    payment.paid_at = remote.paid_at or dt.datetime.now(dt.timezone.utc)
    db.flush()

    _audit(
        db, booking, "Payment captured",
        f"{booking.booking_ref}: {payment.currency} {payment.amount} verified "
        f"against {payment.provider} payment {payment.provider_payment_id} "
        f"({code}).",
    )
    logger.info(
        "Hotel payment captured: payment_id=%s booking=%s provider=%s code=%s",
        payment.customer_hotel_booking_payment_id, booking.booking_ref,
        payment.provider, code,
    )

    # SAME TRANSACTION, SAME LOCK ORDER. The payment row is already locked;
    # confirm_booking() takes the booking row next, so this path is
    # payment -> booking and can never be the other way round.
    confirmed_now = confirm_booking(db, payment, booking)

    return _v(
        DONE, code, "Verified against the provider and captured.",
        status=payment.status, captured_now=True, booking_confirmed_now=confirmed_now,
    )


def confirm_booking(db: Session, payment, booking) -> bool:
    """Move a hotel booking to CONFIRMED, once, on a captured payment.

    Returns True only if THIS call performed the confirmation.

    THE RULE, IN ONE LINE
    A booking is confirmed when a payment against it is ``captured`` and the
    captured amount equals the booking's own ``total_amount`` to the paisa.
    Nothing else confirms a booking: not a webhook body, not a redirect, not a
    browser, not an admin screen.

    WHY IT DOES NOT RE-DECREMENT ROOMS OR TOUCH THE GUESTS
    Because ``create_booking`` already HELD the room-nights (H2 Phase 1) — that is
    what stops two people taking the last room while one of them is still typing.
    This function does not decrement anything a second time; it only PROMOTES the
    held nights to confirmed (so the hold can no longer expire), sets the booking
    status and sends one notification. The promotion is idempotent.
    """
    # LOCK ORDER: payment -> booking. The caller holds the payment row lock.
    locked = db.execute(
        select(CustomerHotelBooking)
        .where(CustomerHotelBooking.customer_hotel_booking_id == booking.customer_hotel_booking_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if locked is None:
        return False

    # ---- idempotence, checked under the lock -----------------------------
    if locked.status == CustomerBookingStatus.CONFIRMED.value:
        # No second notification, no second audit entry.
        return False

    if locked.status in (
        CustomerBookingStatus.CANCELLED.value,
        CustomerBookingStatus.COMPLETED.value,
    ):
        # A cancelled booking that somehow received a capture is a refund
        # question for a human, not something to confirm automatically.
        logger.error(
            "CAPTURED PAYMENT ON A %s HOTEL BOOKING: %s payment_id=%s -- not "
            "confirming; needs manual review.",
            locked.status.upper(), locked.booking_ref,
            payment.customer_hotel_booking_payment_id,
        )
        _audit(
            db, locked, "Payment captured on a non-confirmable booking",
            f"{locked.booking_ref} is {locked.status}; payment "
            f"{payment.provider_payment_id} was captured. Needs review.",
            ok=False,
        )
        return False

    # ---- the two conditions ----------------------------------------------
    if payment.status != CustomerPaymentStatus.CAPTURED.value:
        logger.warning(
            "confirm_booking called for %s with a %s payment; refusing.",
            locked.booking_ref, payment.status,
        )
        return False

    expected_currency = (locked.currency or payment_providers.INR).upper()
    try:
        booking_minor = payment_providers.to_minor(
            Decimal(str(locked.total_amount or 0)), expected_currency
        )
        paid_minor = payment_providers.to_minor(
            Decimal(str(payment.amount or 0)),
            (payment.currency or expected_currency).upper(),
        )
    except payment_providers.PaymentProviderError as exc:
        logger.error("Cannot compare amounts for %s: %s", locked.booking_ref, exc)
        return False

    if (payment.currency or expected_currency).upper() != expected_currency:
        _audit(
            db, locked, "Booking not confirmed",
            f"{locked.booking_ref}: payment is {payment.currency}, booking is "
            f"{expected_currency}.",
            ok=False,
        )
        return False

    if paid_minor != booking_minor:
        # NO PARTIAL PAYMENTS. A capture for anything other than the exact total
        # leaves the booking unconfirmed and visible to a human.
        logger.error(
            "AMOUNT MISMATCH AT CONFIRMATION: %s captured %s, booking is %s (paise).",
            locked.booking_ref, paid_minor, booking_minor,
        )
        _audit(
            db, locked, "Booking not confirmed",
            f"{locked.booking_ref}: captured {paid_minor} paise but the booking "
            f"is {booking_minor} paise. Not confirmed; needs review.",
            ok=False,
        )
        return False

    # ---- FINALISE THE INVENTORY HOLD FIRST, UNDER A LOCK ------------------
    # H2 Phase 1 safety. create_booking HELD the room-nights; this PROMOTES them
    # to confirmed. But a hold that LAPSED before this payment confirmed (slow,
    # async, manual or deferred-sweep) may have been handed to another booking.
    # confirm_reservations re-validates every night under a FOR UPDATE lock and
    # promotes all-or-none; a lost night raises rather than overselling. Done
    # BEFORE the status flip so an unfulfillable booking is never marked
    # confirmed. Only the controlled unfulfillable signal is caught — a real DB
    # error still poisons-and-rolls-back, as before.
    try:
        inventory.confirm_reservations(db, locked.customer_hotel_booking_id)
    except inventory.HotelReservationUnfulfillable as exc:
        # CAPTURED BUT UNFULFILLABLE. Real money, no room. Preserve the capture,
        # do not confirm, void the booking and route to maker-checker refund
        # review. No refund is issued here and no approval is bypassed.
        return _route_captured_but_unfulfillable(db, locked, payment, exc)

    # ---- confirm ----------------------------------------------------------
    previous = locked.status
    locked.status = CustomerBookingStatus.CONFIRMED.value
    db.flush()

    # DELIBERATELY NOT WRAPPED IN try/except. A failed INSERT poisons the
    # surrounding transaction, so swallowing it would leave every later statement
    # failing against a session that can no longer be used. Letting it raise
    # rolls the confirmation back cleanly and the sweep tries again.
    what = locked.hotel_name or "your stay"
    account_service.notify(
        db, locked.customer_id, "booking_confirmed",
        title="Booking confirmed",
        message=(
            f"Your payment for {what} has been received and "
            f"{locked.booking_ref} is confirmed."
        ),
        related_ref=locked.booking_ref,
    )
    # Queue the confirmation email/SMS atomically with the confirmation; the
    # outbox sweep sends it. See booking_confirmation_service.
    booking_confirmation_service.enqueue(db, locked, "hotel")

    _audit(
        db, locked, "Booking confirmed",
        f"{locked.booking_ref}: {previous} -> confirmed on captured payment "
        f"{payment.provider_payment_id} of {payment.currency} {payment.amount}.",
    )
    logger.info(
        "Hotel booking confirmed: %s (payment_id=%s)",
        locked.booking_ref, payment.customer_hotel_booking_payment_id,
    )
    return True


def _route_captured_but_unfulfillable(db: Session, booking, payment, exc) -> bool:
    """A captured payment whose room can no longer be given (an expired hold was
    taken by another booking). Do NOT confirm. Preserve the capture record, void
    the booking, free any lingering holds and open a maker-checker refund-review
    request. No refund is issued and no approval is bypassed. Returns False so the
    verification result reports captured-but-not-confirmed.

    The SAME rules therefore apply on every confirmation path (customer redirect,
    webhook, admin/manual and the deferred sweep), because all of them reach here
    through confirm_booking.
    """
    # Local import avoids a module-load cycle (the booking service imports this
    # module's siblings); the refund-request helper is designed to run inside the
    # caller's transaction (commit=False) — exactly where we are.
    from app.services import customer_hotel_booking_service as hotel_bookings

    booking.status = CustomerBookingStatus.CANCELLED.value
    booking.cancelled_at = dt.datetime.now(dt.timezone.utc)
    # Free this booking's nights (the lost/lapsed holds) so nothing lingers. Safe
    # and idempotent: release flips only still-active rows.
    inventory.release_reservations(db, booking.customer_hotel_booking_id)
    db.flush()

    ref = hotel_bookings._open_refund_request(
        db, booking, payment,
        reason=(
            "Hotel payment was captured but the booking could not be confirmed: the "
            "held room-night was no longer available (an expired hold taken by another "
            "booking). Routed for refund review; the amount is set by the Cancellations "
            "desk and released under maker-checker. Nothing is refunded automatically."
        ),
    )
    account_service.notify(
        db, booking.customer_id, "booking_unfulfillable",
        title="Booking could not be confirmed",
        message=(
            f"We received your payment for {booking.hotel_name or 'your stay'}, but "
            f"{booking.booking_ref} could not be confirmed because the room was no "
            f"longer available. A refund is being reviewed (ref {ref})."
        ),
        related_ref=booking.booking_ref,
    )
    _audit(
        db, booking, "Booking not confirmed — captured but unfulfillable",
        f"{booking.booking_ref}: payment {payment.provider_payment_id} captured for "
        f"{payment.currency} {payment.amount}, but room {exc.room_id} on {exc.stay_date} "
        f"was no longer available; booking voided and routed to refund review {ref}. "
        f"No refund issued automatically.",
        ok=False,
    )
    logger.error(
        "CAPTURED-BUT-UNFULFILLABLE HOTEL BOOKING %s: %s (payment_id=%s refund_review=%s)",
        booking.booking_ref, exc, payment.customer_hotel_booking_payment_id, ref,
    )
    return False


def _apply_non_capture(db: Session, payment, remote, code: str) -> Verification:
    """Apply a non-money status, forward-only."""
    _record_remote(payment, remote)
    current = payment.status
    if payment_providers.is_forward(current, remote.status):
        payment.status = remote.status
        db.flush()
        return _v(
            DONE, code, f"{current!r} -> {remote.status!r} on the provider's word.",
            status=payment.status,
        )
    db.flush()
    return _v(
        DONE, f"{code}_not_applied",
        f"{remote.status!r} does not advance {current!r}; no change.",
        status=payment.status,
    )


def _reject(db: Session, payment, booking, code: str, detail: str) -> Verification:
    """A mismatch. Nothing is captured, and it is recorded loudly.

    The payment status is NOT changed -- a mismatch means we do not know what is
    true, and writing ``failed`` would assert something we have not established.
    """
    db.flush()
    _audit(
        db, booking, "Payment verification rejected",
        f"{booking.booking_ref}: {code} -- {detail}",
        ok=False,
    )
    logger.error(
        "HOTEL PAYMENT VERIFICATION REJECTED: payment_id=%s booking=%s code=%s -- %s",
        payment.customer_hotel_booking_payment_id,
        booking.booking_ref if booking else "?", code, detail,
    )
    return _v(REJECTED, code, detail, status=payment.status)
