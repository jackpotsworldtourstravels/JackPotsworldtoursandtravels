"""The authoritative payment path for CAB bookings.

A copy of ``payment_verification_hotel_service`` for the cab tables, for the
same reason that module is a copy of the package one: the code that decides
money arrived is not edited while other products depend on it. Everything
model-agnostic is imported from ``payment_verification_service``.

THE COPIES MUST NOT DRIFT. Only a verified provider read may capture, only an
exact amount may confirm, slow is never failed — the same rules as the hotel
and package verifiers. What differs here is only what a cab booking adds on
confirmation: ``confirmed_at``, a timeline event, and the ``cab`` outbox entry.

Pending, cancelled and completed are the cab statuses this cares about;
``driver_assigned``/``on_trip``/``no_show`` all come after confirmation, so a
capture landing on one is treated like one landing on a completed booking —
logged for a human, never re-confirmed.
"""

from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerCabBooking,
    CustomerCabBookingEvent,
    CustomerCabBookingPayment,
    CustomerPaymentStatus,
)
from app.services import booking_confirmation_service
from app.services import customer_account_service as account_service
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
    """The authoritative path for a cab payment. Safe to call concurrently.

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
        select(CustomerCabBookingPayment)
        .where(CustomerCabBookingPayment.customer_cab_booking_payment_id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if payment is None:
        return _v(REJECTED, "unknown_payment", f"No local cab payment {payment_id}.")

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

    booking = db.get(CustomerCabBooking, payment.cab_booking_id)
    if booking is None:
        return _v(
            REJECTED, "orphan_payment",
            f"Payment {payment_id} has no booking {payment.cab_booking_id}.",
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
            "Cab verification timed out for payment %s: %s", payment_id, exc
        )
        return _v(
            RETRYABLE, "provider_timeout",
            "The provider did not answer in time; will retry.",
            status=payment.status,
        )
    except payment_providers.PaymentProviderError as exc:
        logger.warning(
            "Cab verification could not reach the provider for %s: %s",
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
    if payment.cab_booking_id != booking.customer_cab_booking_id:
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
        logger.warning("Cab capture timed out for payment %s: %s", payment_id, exc)
        db.flush()
        return _v(
            RETRYABLE, "capture_timeout",
            "The capture call timed out; will retry.", status=payment.status,
        )
    except payment_providers.PaymentProviderError as exc:
        logger.warning("Cab capture refused for payment %s: %s", payment_id, exc)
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
        "Cab payment captured: payment_id=%s booking=%s provider=%s code=%s",
        payment.customer_cab_booking_payment_id, booking.booking_ref,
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
    """Move a cab booking to CONFIRMED, once, on a captured payment.

    Returns True only if THIS call performed the confirmation.

    THE RULE, IN ONE LINE
    A booking is confirmed when a payment against it is ``captured`` and the
    captured amount equals the booking's own ``total_amount`` to the paisa.
    Nothing else confirms a booking: not a webhook body, not a redirect, not a
    browser, not an admin screen.

    WHAT IT WRITES
    The status, ``confirmed_at`` and one timeline event on the booking; one
    in-app notification and the queued confirmation email/SMS for the customer.
    No driver or vehicle is assigned here -- that is the admin desk's job.
    """
    # LOCK ORDER: payment -> booking. The caller holds the payment row lock.
    locked = db.execute(
        select(CustomerCabBooking)
        .where(CustomerCabBooking.customer_cab_booking_id == booking.customer_cab_booking_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if locked is None:
        return False

    # ---- idempotence, checked under the lock -----------------------------
    if locked.status in ("confirmed", "driver_assigned", "on_trip"):
        # Already confirmed (and possibly beyond). No second notification.
        return False

    if locked.status != "pending":
        # A cancelled booking that somehow received a capture is a refund
        # question for a human, not something to confirm automatically.
        logger.error(
            "CAPTURED PAYMENT ON A %s CAB BOOKING: %s payment_id=%s -- not "
            "confirming; needs manual review.",
            locked.status.upper(), locked.booking_ref,
            payment.customer_cab_booking_payment_id,
        )
        _audit(
            db, locked, "Payment captured on a non-confirmable booking",
            f"{locked.booking_ref} is {locked.status}; payment "
            f"{payment.provider_payment_id} was captured. Needs review.",
            ok=False,
        )
        if locked.status == "cancelled" and payment.status == CustomerPaymentStatus.CAPTURED.value:
            # Cab Stage 3: the rider cancelled while the checkout was still in
            # flight. The booking stays cancelled; the money is owed back in
            # full and goes onto the shared cancellation desk, where the refund
            # is made with maker-checker approval. Nothing moves money here.
            from app.services import customer_cab_admin_service as cab_desk  # noqa: PLC0415 - import cycle

            cab_desk.record_capture_after_cancellation(db, locked, payment)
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

    # ---- confirm ----------------------------------------------------------
    previous = locked.status
    locked.status = "confirmed"
    locked.confirmed_at = dt.datetime.now(dt.timezone.utc)
    db.add(CustomerCabBookingEvent(
        cab_booking_id=locked.customer_cab_booking_id, event_type="payment_captured",
        from_status=previous, to_status="confirmed", actor_type="system",
        note=f"Payment of {payment.currency} {payment.amount} received; booking confirmed.",
        visible_to_customer=True,
    ))
    db.flush()

    # DELIBERATELY NOT WRAPPED IN try/except. A failed INSERT poisons the
    # surrounding transaction, so swallowing it would leave every later statement
    # failing against a session that can no longer be used. Letting it raise
    # rolls the confirmation back cleanly and the sweep tries again.
    what = f"your {locked.model_name} cab"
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
    booking_confirmation_service.enqueue(db, locked, "cab")

    _audit(
        db, locked, "Booking confirmed",
        f"{locked.booking_ref}: {previous} -> confirmed on captured payment "
        f"{payment.provider_payment_id} of {payment.currency} {payment.amount}.",
    )
    logger.info(
        "Cab booking confirmed: %s (payment_id=%s)",
        locked.booking_ref, payment.customer_cab_booking_payment_id,
    )
    return True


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
        "CAB PAYMENT VERIFICATION REJECTED: payment_id=%s booking=%s code=%s -- %s",
        payment.customer_cab_booking_payment_id,
        booking.booking_ref if booking else "?", code, detail,
    )
    return _v(REJECTED, code, detail, status=payment.status)
