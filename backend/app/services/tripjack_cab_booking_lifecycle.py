"""The TripJack vendor-booking state machine (0113, remediation plan Phase 1).

NOTHING HERE IS WIRED UP YET. No sweep loop, no router, no admin endpoint
calls into this module — that is Phase 2 onward. Phase 1 is the state
machine itself: the schema (0113), the attempt log, and these functions,
proven by their own tests. A caller today is only a test or a future manual
admin action; a TripJack-sourced booking's vendor side does not move on its
own until Phase 2 exists.

THREE RULES THIS MODULE NEVER BREAKS (the remediation plan's corrections):

  1. AMBIGUOUS WRITES ARE NEVER RETRIED AUTOMATICALLY. A timeout or transport
     failure on ``create_booking``, ``create_payment`` or
     ``amendment_cancellation`` means the outcome at TripJack is genuinely
     unknown — not failed. It lands in a ``*_unknown`` state and stays there
     until a human resolves it with TripJack directly (see
     ``docs/tripjack-cab-reconciliation-runbook.md``) and calls
     ``attach_known_vendor_id`` or ``clear_to_retry``. A CLEAN refusal is
     different and is classified further — see ``classify_error``.

  2. A VENDOR PRICE INCREASE NEVER AUTHORIZES AN EXTRA CHARGE ON ITS OWN, NOT
     EVEN WITH ADMIN APPROVAL. ``totalPrice`` from the booking response is
     compared against ``vendor_total_fare`` (TripJack's own frozen quote
     total) — never against ``total_amount`` (the customer's selling price,
     which also carries ``agent_markup_amount``, a different basis). A price
     that is the same or LOWER proceeds automatically — it can never cost the
     customer more. A price INCREASE beyond tolerance stops at
     ``price_increase_pending_consent``; only ``approve_price_increase_with_consent``
     (which requires a human to say how the customer consented) or
     ``abandon_booking`` moves it further. No automatic additional HDFC charge
     exists — that is explicitly Phase 5 work, not built here.

  3. NO UNDOCUMENTED ``paymentStatus`` VALUE IS EVER TRUSTED TO MEAN "PAID".
     A successful ``create_payment`` always stops at
     ``payment_awaiting_manual_verification``. ``settings.
     tripjack_cab_payment_confirmation_value`` is ``None`` until a real UAT
     response and TripJack's own confirmation establish the true value; while
     it is ``None``, nothing here even attempts an automatic check. Reaching
     ``paid`` requires the explicit human action ``mark_paid_confirmed``.

RETRY CLASSIFICATION (``classify_error``): a clean refusal from TripJack is
split into PERMANENT (a 400/validation refusal — retrying the same data would
never help) and RETRYABLE (a 5xx, or any refusal we don't yet recognise —
conservatively retryable, bounded by ``settings.tripjack_cab_max_retry_attempts``),
alongside AMBIGUOUS (timeout/transport — rule 1) and CONFIG_ERROR (401 — OUR
credential, not this booking's problem; every booking would fail the same
way, so this is never written onto one booking as a permanent failure).

TRANSACTION ARCHITECTURE (added after the Phase 1 code review found the
original flush-only version was not actually durable — see the review's
"critical issue"). Every external TripJack call is bracketed by two SEPARATE,
independently committed transactions, with no database transaction and no row
lock held across the call itself:

  TRANSACTION 1 — CLAIM (``_claim``). One atomic, conditional ``UPDATE``
  (compare-and-swap on ``tripjack_booking_status``): the database decides
  which of two racing callers gets to proceed, not Python, and not a lock
  held over time. It also persists the ``started`` attempt row and a lease
  (``tripjack_lease_token`` / ``tripjack_lease_expires_at``) in the SAME
  commit. Once this commits, the claim is durable even if the process dies
  one instruction later.

  EXTERNAL CALL. No open transaction, no row lock. A long HTTP call no
  longer ties up a database connection or blocks a concurrent, unrelated
  claim on the same row (it still blocks a SECOND claim on the same
  operation, because the conditional UPDATE's WHERE clause no longer matches
  once the first claim has moved the status off the eligible list).

  TRANSACTION 2 — RESULT (``_record_booking_result`` / ``_record_payment_
  result``). A fresh, short transaction: re-fetch, check the lease is still
  ours (it won't be if it expired and reconciliation already reclaimed it —
  see below), persist the vendor id / outcome, clear the lease, commit. The
  vendor booking id is committed on its own, before the price check runs, so
  a crash during the price check can never lose it.

  CRASH RECOVERY (``reconcile_expired_leases``). A booking left resting at
  the intermediate ``creating``/``paying`` status with an EXPIRED lease was
  interrupted somewhere between the claim and the result — every one of the
  five crash points the remediation plan named (right after the claim
  commits, during the HTTP call, after a successful response but before the
  id is saved, during payment, after a payment response but before it is
  saved) leaves exactly this signature, because the claim and the result are
  two separate commits with nothing but the lease in between. An expired
  lease is NEVER treated as "safe to retry automatically" — it degrades to
  the matching ``*_unknown`` state, exactly like a timeout, and only a human
  resolves it from there. Call this at startup and periodically (Phase 2).
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import uuid
from typing import Any, Literal, Mapping

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.tripjack_cab import exceptions as tj_exc
from app.integrations.tripjack_cab import schemas
from app.models_customer import CustomerCabBooking, CustomerCabTripJackAttempt
from app.services import cab_supplier_service as supplier

logger = logging.getLogger(__name__)

Classification = Literal["permanent", "retryable", "ambiguous", "config_error"]

#: Vendor-fare tolerance (rupees) — floating point / rounding slack only.
PRICE_TOLERANCE = 1.0

#: How long a claim's lease is honoured. An operation that is still
#: genuinely in flight past this window is indistinguishable from a crashed
#: one, so it is treated as one (see ``reconcile_expired_leases``).
LEASE_DURATION = dt.timedelta(minutes=10)

#: States :func:`advance_booking_creation` may claim from. Anything else (a
#: `*_unknown`, `price_increase_pending_consent`, `creating`, or later state)
#: is left alone — not a no-op accident, the whole point of the claim.
_CREATABLE = (None, "not_started", "creation_failed")
#: ``payment_failed`` is included so a bounded automatic retry can resume.
_PAYABLE = ("payment_pending", "payment_failed")

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"\b\d{10}\b")


class TripJackSupplierMisconfigured(Exception):
    """Raised instead of touching the booking's state at all. A 401 is OUR
    credential problem, not this booking's — every other pending booking
    would fail identically, so nothing here marks one booking permanently
    failed for a deployment issue. The caller (Phase 2's sweep) should stop
    processing and alert loudly rather than keep going booking by booking."""


class OperationAlreadyClaimed(Exception):
    """Not an error in the usual sense — the booking is not (or is no longer)
    in a state this operation may act from: another caller already claimed
    it, it already moved on, or it is resting in a state only a human may
    advance (an ``*_unknown`` state, a price-increase hold, etc). Callers
    treat this as "nothing to do this tick", the same as any other no-op."""


def classify_error(exc: Exception) -> Classification:
    """How a TripJack exception should be handled. See the module docstring."""
    if isinstance(exc, tj_exc.TripJackNotConfigured):
        return "config_error"
    if isinstance(exc, (tj_exc.TripJackTimeout, tj_exc.TripJackTransportError)):
        return "ambiguous"
    if isinstance(exc, tj_exc.TripJackAPIError):
        if exc.status == 401:
            return "config_error"
        if exc.status == 400:
            return "permanent"
        # Any other status, or a success:false envelope carrying only a
        # `code` (no HTTP status at all) — conservative default: a wasted,
        # CAPPED retry is the safer mistake than wrongly giving up on a
        # booking we might still be able to complete. Revisit once real UAT
        # failures show us more of TripJack's own error vocabulary.
        return "retryable"
    return "retryable"


# ---------------------------------------------------------------------------
# Redaction — correction 5. Never the apiKey (a header, never part of a body
# any of these functions are given); only passenger-identifying fields.
# ---------------------------------------------------------------------------
def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            lk = k.lower()
            if lk == "firstname" and v:
                out[k] = f"{str(v)[:1]}***"
            elif lk == "lastname" and v:
                out[k] = f"{str(v)[:1]}***"
            elif lk == "email" and v and "@" in str(v):
                out[k] = f"***@{str(v).rsplit('@', 1)[-1]}"
            elif lk in ("phone", "mobile", "contactnumber") and v:
                s = str(v)
                out[k] = ("*" * max(0, len(s) - 4)) + s[-4:]
            else:
                out[k] = _redact(v)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    return value


def _redact_message(text: str | None) -> str | None:
    """Best-effort redaction of a free-text error message, which might
    (rarely — TripJack's refusal text could in principle echo back a
    request field) contain an email or a 10-digit phone number. This is a
    pattern match over free text, not the structured, key-based masking
    ``_redact`` does on a request/response body — it cannot catch every
    shape, but it covers the two realistic cases for this codebase's data."""
    if not text:
        return text
    text = _EMAIL_RE.sub(lambda m: f"***@{m.group(0).split('@')[-1]}", text)
    text = _PHONE_RE.sub(lambda m: f"{'*' * 6}{m.group(0)[-4:]}", text)
    return text


# ---------------------------------------------------------------------------
# Attempt logging
# ---------------------------------------------------------------------------
def _attempt_count(db: Session, booking_id: int, operation: str) -> int:
    return db.scalar(
        select(func.count()).select_from(CustomerCabTripJackAttempt).where(
            CustomerCabTripJackAttempt.cab_booking_id == booking_id,
            CustomerCabTripJackAttempt.operation == operation,
        )
    ) or 0


def _finish_attempt(
    db: Session, attempt: CustomerCabTripJackAttempt, outcome: str, *,
    response: Any = None, error: str | None = None,
) -> None:
    attempt.outcome = outcome
    attempt.response_json = _redact(response) if isinstance(response, (dict, list, tuple)) else None
    attempt.error_detail = _redact_message(error)
    attempt.finished_at = dt.datetime.now(dt.timezone.utc)
    db.flush()


def _logged_read(db: Session, booking_id: int, operation: str, params: dict, call) -> Any:
    """A read-only TripJack call (``get_booking_details``). Idempotent and
    safe to retry freely, so it needs none of the claim/lease ceremony —
    just a durable, redacted record of what was asked and what came back,
    committed as one transaction once the call returns (or raises)."""
    n = _attempt_count(db, booking_id, operation) + 1
    attempt = CustomerCabTripJackAttempt(
        cab_booking_id=booking_id, operation=operation, attempt_number=n, outcome="started",
        request_json=_redact(params),
    )
    db.add(attempt)
    db.flush()
    try:
        result = call()
    except Exception as exc:  # noqa: BLE001
        classification = classify_error(exc)
        _finish_attempt(db, attempt, "timeout" if classification == "ambiguous" else "refused", error=str(exc))
        db.commit()
        raise
    _finish_attempt(db, attempt, "success", response=result)
    db.commit()
    return result


# ---------------------------------------------------------------------------
# Locking — only for the short, purely-internal manual actions below, which
# make no external call while the lock is held. FOR UPDATE is skipped on
# SQLite (no row locking at all there; the test suite proves the state
# machine's logic on SQLite, and the claim/lease mechanism's atomicity is
# proven separately, under real concurrent connections — see the test file).
# ---------------------------------------------------------------------------
def _lock_booking(db: Session, booking_id: int) -> CustomerCabBooking:
    stmt = select(CustomerCabBooking).where(CustomerCabBooking.customer_cab_booking_id == booking_id)
    if db.get_bind().dialect.name != "sqlite":
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one()


def _passenger_from_booking(booking: CustomerCabBooking) -> dict:
    parts = (booking.contact_name or "").strip().split(" ", 1)
    first, last = (parts[0], parts[1]) if len(parts) == 2 else (parts[0] if parts else "", "")
    return {
        "firstName": first, "lastName": last,
        "email": booking.contact_email or "", "phone": booking.contact_phone or "",
    }


def _quote_from_breakdown(booking: CustomerCabBooking) -> schemas.CabQuote:
    breakdown = booking.fare_breakdown or {}
    fare = breakdown.get("fare") or {}
    return schemas.CabQuote(
        vendor_id=int(breakdown.get("vendor_id") or 0),
        vehicle_category_id=breakdown.get("vehicle_category_id") or booking.category,
        vehicle_type_id=breakdown.get("vehicle_type_id") or "",
        quotation_id=breakdown.get("quotation_id") or "", quote_child_id=breakdown.get("quote_child_id") or "",
        fare=schemas.FareBreakup(
            onward_fare=fare.get("onward_fare", 0), backward_fare=fare.get("backward_fare", 0),
            total_fare=fare.get("total_fare", 0), onward_tax=fare.get("onward_tax", 0),
            backward_tax=fare.get("backward_tax", 0), total_tax=0,
        ),
        pax_count=booking.seats, luggage_count=0,
    )


def _booking_request(booking: CustomerCabBooking) -> tuple[dict, dict]:
    """Builds the real call kwargs and a redacted copy for the attempt log,
    from data already on the row — no side effects, safe to call before
    claiming anything."""
    breakdown = booking.fare_breakdown or {}
    quote = _quote_from_breakdown(booking)
    fare = breakdown.get("fare") or {}
    pricing_info = {
        "netAmount": f"{fare.get('onward_fare', 0) + fare.get('backward_fare', 0):.2f}",
        "addonsPrice": "0.00", "agentMarkup": float(booking.agent_markup_amount or 0),
        "agentMarkupSplitup": {"onwardJourneyMarkup": 0, "returnJourneyMarkup": 0},
        "grossAmount": f"{fare.get('total_fare', 0):.2f}",
    }
    passenger = _passenger_from_booking(booking)
    kwargs = {
        "journey_info": breakdown.get("journey_info") or {}, "route_detail": breakdown.get("route_detail") or {},
        "quote": quote, "pricing_info": pricing_info, "passenger": passenger,
        "agent_email": settings.tripjack_agent_email or "", "agent_phone": settings.tripjack_agent_phone or "",
        "agent_id": settings.tripjack_agent_id or 0,
    }
    redacted = _redact({
        "journeyInfo": kwargs["journey_info"], "routeDetail": kwargs["route_detail"],
        "pricingInfo": pricing_info, "passengerDetail": passenger,
    })
    return kwargs, redacted


# ---------------------------------------------------------------------------
# TRANSACTION 1 — CLAIM
# ---------------------------------------------------------------------------
def _eligibility_condition(from_states: tuple):
    names = [s for s in from_states if s is not None]
    cond = CustomerCabBooking.tripjack_booking_status.in_(names)
    if None in from_states:
        cond = or_(CustomerCabBooking.tripjack_booking_status.is_(None), cond)
    return cond


def _claim(
    db: Session, booking_id: int, operation: str, *, from_states: tuple, claiming_state: str, request: dict,
) -> tuple[int, str]:
    """One atomic, conditional ``UPDATE`` — the database, not Python, decides
    which of two racing callers gets to proceed. Commits immediately: by the
    time this returns, the claim (and the ``started`` attempt row) is
    durable, and nothing is holding a lock or a transaction open. Raises
    :class:`OperationAlreadyClaimed` if zero rows matched."""
    lease_token = str(uuid.uuid4())
    lease_expires = dt.datetime.now(dt.timezone.utc) + LEASE_DURATION
    stmt = (
        update(CustomerCabBooking)
        .where(CustomerCabBooking.customer_cab_booking_id == booking_id, _eligibility_condition(from_states))
        .values(
            tripjack_booking_status=claiming_state, tripjack_lease_token=lease_token,
            tripjack_lease_expires_at=lease_expires,
        )
        .execution_options(synchronize_session="fetch")
    )
    result = db.execute(stmt)
    if result.rowcount != 1:
        db.rollback()
        raise OperationAlreadyClaimed(
            f"Booking {booking_id} is not eligible for {operation} right now (already claimed, "
            "or not in an eligible state)."
        )
    n = _attempt_count(db, booking_id, operation) + 1
    attempt = CustomerCabTripJackAttempt(
        cab_booking_id=booking_id, operation=operation, attempt_number=n, outcome="started",
        lease_token=lease_token, request_json=request,
    )
    db.add(attempt)
    db.commit()
    db.expire_all()
    return attempt.customer_cab_tripjack_attempt_id, lease_token


def _mark_failed_permanent(db: Session, booking_id: int) -> CustomerCabBooking:
    db.execute(
        update(CustomerCabBooking).where(CustomerCabBooking.customer_cab_booking_id == booking_id)
        .values(tripjack_booking_status="failed_permanent")
    )
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


# ---------------------------------------------------------------------------
# Step 1 — create the vendor booking
# ---------------------------------------------------------------------------
def advance_booking_creation(db: Session, booking: CustomerCabBooking) -> CustomerCabBooking:
    """Create the vendor booking, exactly once, and never charge more than the
    vendor quoted without a human's say. A no-op outside ``_CREATABLE``
    states — in particular, NEVER touches a ``*_unknown``,
    ``price_increase_pending_consent``, or in-flight (``creating``) booking;
    those move only through the manual actions below or, for a ``booking_
    created`` row whose price check never finished, :func:`resume_price_check`."""
    booking_id = booking.customer_cab_booking_id
    current = db.get(CustomerCabBooking, booking_id)
    if current.source_supplier != "tripjack":
        raise ValueError("advance_booking_creation is only for source_supplier='tripjack' bookings.")
    if current.tripjack_booking_id or current.tripjack_booking_status not in _CREATABLE:
        return current
    if _attempt_count(db, booking_id, "create_booking") >= settings.tripjack_cab_max_retry_attempts:
        return _mark_failed_permanent(db, booking_id)

    tj_client = supplier.client()  # fail fast if TripJack is disabled — before claiming anything
    request_kwargs, redacted_request = _booking_request(current)
    previous_status = current.tripjack_booking_status

    try:
        attempt_id, lease_token = _claim(
            db, booking_id, "create_booking", from_states=_CREATABLE, claiming_state="creating",
            request=redacted_request,
        )
    except OperationAlreadyClaimed:
        db.expire_all()
        return db.get(CustomerCabBooking, booking_id)

    # --- EXTERNAL CALL: no open transaction, no row lock held. -------------
    try:
        result = tj_client.create_booking(**request_kwargs)
    except Exception as exc:  # noqa: BLE001 — classified in _record_booking_result
        return _record_booking_result(
            db, booking_id, attempt_id, lease_token, result=None, error=exc, previous_status=previous_status,
        )
    return _record_booking_result(
        db, booking_id, attempt_id, lease_token, result=result, error=None, previous_status=previous_status,
    )


def _record_booking_result(
    db: Session, booking_id: int, attempt_id: int, lease_token: str, *,
    result, error: Exception | None, previous_status: str | None,
) -> CustomerCabBooking:
    """TRANSACTION 2 — RESULT. Fresh, short transaction: re-fetch, confirm
    the lease is still ours, persist, clear the lease, commit."""
    booking = db.get(CustomerCabBooking, booking_id)
    attempt = db.get(CustomerCabTripJackAttempt, attempt_id)
    if booking.tripjack_lease_token != lease_token:
        db.rollback()
        logger.critical(
            "TripJack cab: lease for booking %s (attempt %s, create_booking) was reclaimed before the "
            "result could be recorded — DISCARDED (error=%s). If TripJack actually created a booking, "
            "it is now only recoverable via manual reconciliation (see the runbook).",
            booking_id, attempt_id, error is not None,
        )
        return booking

    if error is None:
        _finish_attempt(db, attempt, "success", response=dict(result.raw))
        booking.tripjack_booking_id = result.booking_id
        booking.tripjack_booking_status = "booking_created"  # deliberately transient — see resume_price_check
        booking.tripjack_lease_token = None
        booking.tripjack_lease_expires_at = None
        try:
            db.commit()
        except Exception:
            logger.critical(
                "TripJack cab: booking %s succeeded at TripJack (vendor id %s) but COMMITTING that result "
                "FAILED. Recoverable via lease-expiry reconciliation (routes to booking_creation_unknown) "
                "once the still-set lease expires — nothing here retries automatically.",
                booking_id, result.booking_id,
            )
            raise
        db.expire_all()
        return _advance_price_check(db, booking_id, result.total_price)

    classification = classify_error(error)
    _finish_attempt(db, attempt, "timeout" if classification == "ambiguous" else "refused", error=str(error))
    booking.tripjack_lease_token = None
    booking.tripjack_lease_expires_at = None
    if classification == "config_error":
        # OUR credential, not this booking's problem — every other pending
        # booking would fail identically, so this one is restored to exactly
        # the state it was claimed from, not left stuck at "creating".
        booking.tripjack_booking_status = previous_status
        db.commit()
        db.expire_all()
        raise TripJackSupplierMisconfigured(str(error))
    if classification == "ambiguous":
        booking.tripjack_booking_status = "booking_creation_unknown"
    elif classification == "permanent":
        booking.tripjack_booking_status = "failed_permanent"
        booking.tripjack_admin_note = (
            f"{booking.tripjack_admin_note or ''}\ncreate_booking refused (permanent): "
            f"{_redact_message(str(error))}"
        ).strip()
    else:
        booking.tripjack_booking_status = "creation_failed"
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


def _advance_price_check(db: Session, booking_id: int, actual_total_price: float) -> CustomerCabBooking:
    booking = db.get(CustomerCabBooking, booking_id)
    expected = float(booking.vendor_total_fare or 0)
    actual = float(actual_total_price or 0)
    if actual <= expected + PRICE_TOLERANCE:
        # Same price, or CHEAPER — never costs the customer more, so no
        # consent is needed. Proceeds straight to payment.
        booking.tripjack_booking_status = "payment_pending"
    else:
        booking.tripjack_booking_status = "price_increase_pending_consent"
        booking.tripjack_admin_note = (
            f"{booking.tripjack_admin_note or ''}\nTripJack's confirmed total ({actual}) exceeds the quoted "
            f"vendor fare ({expected}) by {actual - expected:.2f}. Blocked pending customer consent — see "
            "approve_price_increase_with_consent."
        ).strip()
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


def resume_price_check(db: Session, booking: CustomerCabBooking) -> CustomerCabBooking:
    """A booking can rest at ``booking_created`` (vendor id saved, price
    check not yet run) if the process died between the two commits inside
    :func:`_record_booking_result`. Re-fetches the LIVE total via
    ``get_booking_details`` rather than trusting any remembered value, and
    resumes. A no-op if the booking has already moved on. Intended to be
    called by Phase 2's sweep for any row resting here; safe to call by hand
    in the meantime."""
    booking_id = booking.customer_cab_booking_id
    current = db.get(CustomerCabBooking, booking_id)
    if current.tripjack_booking_status != "booking_created" or not current.tripjack_booking_id:
        return current
    rows = _logged_read(
        db, booking_id, "get_booking_details", {"bookingIds": current.tripjack_booking_id},
        lambda: supplier.client().get_booking_details(current.tripjack_booking_id),
    )
    row = dict(rows[0]) if rows else {}
    return _advance_price_check(db, booking_id, float(row.get("totalPrice") or 0))


# ---------------------------------------------------------------------------
# Manual resolution — price increase (correction 1)
# ---------------------------------------------------------------------------
def approve_price_increase_with_consent(
    db: Session, booking: CustomerCabBooking, *, admin_name: str, consent_note: str,
) -> CustomerCabBooking:
    """A human records how the customer agreed to pay the higher vendor
    price (an additional charge collected some other way — this function
    does NOT itself move any money; the automatic additional-HDFC-charge
    flow is Phase 5 work, not built here). Only this — or
    :func:`abandon_booking` — may move a booking out of
    ``price_increase_pending_consent``. NOTE for Phase 2: ``admin_name`` must
    come from an authenticated backend identity once an admin endpoint calls
    this — it is accepted as a plain string here only because no caller
    exists yet."""
    booking = _lock_booking(db, booking.customer_cab_booking_id)
    if booking.tripjack_booking_status != "price_increase_pending_consent":
        db.rollback()
        raise ValueError("Booking is not awaiting price-increase consent.")
    if not consent_note.strip():
        db.rollback()
        raise ValueError("A consent note is required — record how/when the customer agreed.")
    booking.tripjack_admin_note = f"{booking.tripjack_admin_note or ''}\n[{admin_name}] CONSENT: {consent_note}".strip()
    booking.tripjack_booking_status = "payment_pending"
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking.customer_cab_booking_id)


def abandon_booking(db: Session, booking: CustomerCabBooking, *, admin_name: str, reason: str) -> CustomerCabBooking:
    """Give up on this vendor booking (price increase rejected, or a
    ``booking_creation_unknown``/``payment_unknown`` resolved as unrecoverable).
    Does not touch the customer's own booking ``status`` or trigger a
    refund — that wiring is Phase 3; this only stops the TripJack side."""
    booking_id = booking.customer_cab_booking_id
    booking = _lock_booking(db, booking_id)
    booking.tripjack_booking_status = "failed_permanent"
    booking.tripjack_lease_token = None
    booking.tripjack_lease_expires_at = None
    booking.tripjack_admin_note = f"{booking.tripjack_admin_note or ''}\n[{admin_name}] ABANDONED: {reason}".strip()
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


# ---------------------------------------------------------------------------
# Manual resolution — an ambiguous booking-creation outcome (correction 1)
# ---------------------------------------------------------------------------
def attach_known_vendor_id(
    db: Session, booking: CustomerCabBooking, *, vendor_booking_id: str, admin_name: str, note: str,
) -> CustomerCabBooking:
    """TripJack support confirmed the booking WAS created despite our timeout.
    Re-fetches ``get_booking_details`` to recover its real totalPrice before
    running the same price check a clean create_booking response would have.
    The external call happens with no lock held; only the brief write at the
    end is locked."""
    booking_id = booking.customer_cab_booking_id
    current = db.get(CustomerCabBooking, booking_id)
    if current.tripjack_booking_status != "booking_creation_unknown":
        raise ValueError("Booking is not in booking_creation_unknown.")
    rows = _logged_read(
        db, booking_id, "get_booking_details", {"bookingIds": vendor_booking_id},
        lambda: supplier.client().get_booking_details(vendor_booking_id),
    )
    row = dict(rows[0]) if rows else {}

    locked = _lock_booking(db, booking_id)
    if locked.tripjack_booking_status != "booking_creation_unknown":
        db.rollback()
        return locked  # someone else already resolved it in the meantime
    locked.tripjack_booking_id = vendor_booking_id
    locked.tripjack_booking_status = "booking_created"
    locked.tripjack_admin_note = f"{locked.tripjack_admin_note or ''}\n[{admin_name}] RECONCILED: {note}".strip()
    db.commit()
    db.expire_all()
    return _advance_price_check(db, booking_id, float(row.get("totalPrice") or 0))


def clear_to_retry(db: Session, booking: CustomerCabBooking, *, admin_name: str, note: str) -> CustomerCabBooking:
    """TripJack support confirmed NOTHING was created (``booking_creation_
    unknown``) or that the wallet was NOT debited (``payment_unknown``) —
    safe to let the normal (bounded, automatic) retry path try again."""
    booking_id = booking.customer_cab_booking_id
    booking = _lock_booking(db, booking_id)
    if booking.tripjack_booking_status not in ("booking_creation_unknown", "payment_unknown"):
        db.rollback()
        raise ValueError("Booking is not in an ambiguous state.")
    booking.tripjack_admin_note = f"{booking.tripjack_admin_note or ''}\n[{admin_name}] CLEARED: {note}".strip()
    booking.tripjack_booking_status = (
        "not_started" if booking.tripjack_booking_status == "booking_creation_unknown" else "payment_failed"
    )
    booking.tripjack_lease_token = None
    booking.tripjack_lease_expires_at = None
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


# ---------------------------------------------------------------------------
# Step 2 — pay for it, then verify (manually — correction 3)
# ---------------------------------------------------------------------------
def advance_payment(db: Session, booking: CustomerCabBooking) -> CustomerCabBooking:
    """Debit the TripJack wallet, once. Never reaches ``paid`` on its own —
    stops at ``payment_awaiting_manual_verification`` regardless of what
    ``create_payment`` returns, because that response's shape is
    undocumented. See :func:`mark_paid_confirmed`."""
    booking_id = booking.customer_cab_booking_id
    current = db.get(CustomerCabBooking, booking_id)
    if current.tripjack_booking_status not in _PAYABLE:
        return current
    if not current.tripjack_booking_id:
        raise ValueError("Cannot pay for a booking with no vendor booking id.")
    if _attempt_count(db, booking_id, "create_payment") >= settings.tripjack_cab_max_retry_attempts:
        return _mark_failed_permanent(db, booking_id)

    tj_client = supplier.client()  # fail fast if TripJack is disabled — before claiming anything
    amount = float(current.vendor_total_fare or 0)
    request_kwargs = {
        "amount": amount, "pay_user_id": settings.tripjack_pay_user_id or "", "booking_id": current.tripjack_booking_id,
    }
    redacted = _redact({"amount": amount, "bookingId": current.tripjack_booking_id})
    previous_status = current.tripjack_booking_status

    try:
        attempt_id, lease_token = _claim(
            db, booking_id, "create_payment", from_states=_PAYABLE, claiming_state="paying", request=redacted,
        )
    except OperationAlreadyClaimed:
        db.expire_all()
        return db.get(CustomerCabBooking, booking_id)

    # --- EXTERNAL CALL: no open transaction, no row lock held. -------------
    try:
        response = tj_client.create_payment(**request_kwargs)
    except Exception as exc:  # noqa: BLE001 — classified in _record_payment_result
        return _record_payment_result(
            db, booking_id, attempt_id, lease_token, amount=amount, response=None, error=exc,
            previous_status=previous_status,
        )
    return _record_payment_result(
        db, booking_id, attempt_id, lease_token, amount=amount, response=response, error=None,
        previous_status=previous_status,
    )


def _record_payment_result(
    db: Session, booking_id: int, attempt_id: int, lease_token: str, *,
    amount: float, response, error: Exception | None, previous_status: str | None,
) -> CustomerCabBooking:
    """TRANSACTION 2 — RESULT, for payment."""
    booking = db.get(CustomerCabBooking, booking_id)
    attempt = db.get(CustomerCabTripJackAttempt, attempt_id)
    if booking.tripjack_lease_token != lease_token:
        db.rollback()
        logger.critical(
            "TripJack cab: lease for booking %s (attempt %s, create_payment) was reclaimed before the "
            "result could be recorded — DISCARDED (error=%s). If the wallet was actually debited, this "
            "needs manual reconciliation via get_booking_details.", booking_id, attempt_id, error is not None,
        )
        return booking

    if error is None:
        _finish_attempt(db, attempt, "success", response=response if isinstance(response, dict) else None)
        booking.tripjack_payment_amount = amount
        booking.tripjack_booking_status = "payment_awaiting_manual_verification"
        booking.tripjack_lease_token = None
        booking.tripjack_lease_expires_at = None
        try:
            db.commit()
        except Exception:
            logger.critical(
                "TripJack cab: create_payment succeeded for booking %s but COMMITTING that result FAILED. "
                "Recoverable via lease-expiry reconciliation (routes to payment_unknown) once the "
                "still-set lease expires — nothing here retries automatically.", booking_id,
            )
            raise
        db.expire_all()
        return db.get(CustomerCabBooking, booking_id)

    classification = classify_error(error)
    _finish_attempt(db, attempt, "timeout" if classification == "ambiguous" else "refused", error=str(error))
    booking.tripjack_lease_token = None
    booking.tripjack_lease_expires_at = None
    if classification == "config_error":
        booking.tripjack_booking_status = previous_status
        db.commit()
        db.expire_all()
        raise TripJackSupplierMisconfigured(str(error))
    if classification == "ambiguous":
        booking.tripjack_booking_status = "payment_unknown"
    elif classification == "permanent":
        booking.tripjack_booking_status = "failed_permanent"
        booking.tripjack_admin_note = (
            f"{booking.tripjack_admin_note or ''}\ncreate_payment refused (permanent): "
            f"{_redact_message(str(error))}"
        ).strip()
    else:
        booking.tripjack_booking_status = "payment_failed"
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


def check_payment_status_only(db: Session, booking: CustomerCabBooking) -> Mapping[str, Any]:
    """Read-only reconciliation call — ``get_booking_details``. ALWAYS the
    first action before ever retrying a payment from ``payment_unknown``
    (never a blind second ``create_payment``). Returns the raw (redacted-on-
    log-only) row for a human to read; does not itself change any state,
    because no documented value is known to mean "paid" yet."""
    if not booking.tripjack_booking_id:
        raise ValueError("No vendor booking id to look up.")
    rows = _logged_read(
        db, booking.customer_cab_booking_id, "get_booking_details", {"bookingIds": booking.tripjack_booking_id},
        lambda: supplier.client().get_booking_details(booking.tripjack_booking_id),
    )
    return dict(rows[0]) if rows else {}


def mark_paid_confirmed(db: Session, booking: CustomerCabBooking, *, admin_name: str, note: str) -> CustomerCabBooking:
    """The ONLY way a booking reaches ``paid``. Requires a human to say they
    verified it with TripJack directly (phone/portal/support channel) —
    never inferred from any field in ``create_payment`` or
    ``get_booking_details``'s response, per correction 3."""
    booking_id = booking.customer_cab_booking_id
    booking = _lock_booking(db, booking_id)
    if booking.tripjack_booking_status != "payment_awaiting_manual_verification":
        db.rollback()
        raise ValueError("Booking is not awaiting manual payment verification.")
    if not note.strip():
        db.rollback()
        raise ValueError("A verification note is required — say how this was confirmed with TripJack.")
    booking.tripjack_booking_status = "paid"
    booking.tripjack_payment_verified_by = admin_name
    booking.tripjack_payment_verified_at = dt.datetime.now(dt.timezone.utc)
    booking.tripjack_admin_note = f"{booking.tripjack_admin_note or ''}\n[{admin_name}] PAID CONFIRMED: {note}".strip()
    db.commit()
    db.expire_all()
    return db.get(CustomerCabBooking, booking_id)


# ---------------------------------------------------------------------------
# Startup / crash recovery
# ---------------------------------------------------------------------------
def reconcile_expired_leases(db: Session) -> dict[str, int]:
    """A booking resting at ``creating``/``paying`` whose lease has EXPIRED
    was interrupted somewhere between the claim and the result — see the
    module docstring's "CRASH RECOVERY" section for why this one check
    covers all five crash points the remediation plan named. Never assumes
    success OR failure: always degrades to the matching ``*_unknown`` state,
    exactly like a timeout, for a human to resolve. Idempotent — safe to
    call at startup and periodically (Phase 2)."""
    now = dt.datetime.now(dt.timezone.utc)
    stuck = db.scalars(
        select(CustomerCabBooking).where(
            CustomerCabBooking.tripjack_booking_status.in_(("creating", "paying")),
            CustomerCabBooking.tripjack_lease_expires_at.is_not(None),
            CustomerCabBooking.tripjack_lease_expires_at < now,
        )
    ).all()
    flagged = 0
    for booking in stuck:
        attempt = db.scalars(
            select(CustomerCabTripJackAttempt).where(
                CustomerCabTripJackAttempt.cab_booking_id == booking.customer_cab_booking_id,
                CustomerCabTripJackAttempt.lease_token == booking.tripjack_lease_token,
            )
        ).first()
        if attempt is not None and attempt.outcome == "started":
            attempt.outcome = "unknown"
            attempt.error_detail = "Lease expired before a result was recorded — interrupted by a crash or a lost connection."
            attempt.finished_at = now
        booking.tripjack_booking_status = (
            "booking_creation_unknown" if booking.tripjack_booking_status == "creating" else "payment_unknown"
        )
        booking.tripjack_lease_token = None
        booking.tripjack_lease_expires_at = None
        flagged += 1
    db.commit()
    db.expire_all()
    return {"seen": len(stuck), "flagged": flagged}
