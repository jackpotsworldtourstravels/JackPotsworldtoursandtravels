"""Zero Cancellation — Product C: claim creation & eligibility (Increment 3B).

SCOPE. Create a ZC claim, validate eligibility, link it to exactly ONE backing
``CustomerCancellationRequest``, compute the partial benefit under the approved
R1.8/R1.9 reservation rules, and take the claim up to submission for admin review.
NOTHING ELSE: no admin approval, no payout, no refund execution/authorization, no
notifications, no routers, no UI, no live supplier integration.

REUSE, NOT A SECOND SYSTEM. The backing cancellation is the existing
``CustomerCancellationRequest`` resolved by the existing admin service's lookup and
reference allocator. Its one-open-request guard and reference format are reused
verbatim. NOTE (reported as a decision/gap): the convenience wrapper
``customer_cancellation_admin_service.create_request`` COMMITS internally, which
would make an atomic "cancellation + claim, roll back both on failure" impossible.
To honour the atomicity the increment requires, when NO open cancellation exists this
service creates the SAME ``CustomerCancellationRequest`` row inline (same model, same
one-open guard, same ``next_reference``) within the single claim transaction, so a
claim failure rolls the new cancellation back and never leaves a dangling request.
The row is identical to one the normal flow makes, so the admin cancellation desk
(``decide`` etc.) keeps working on it unchanged, and the normal cancellation flow
stays usable even when a ZC claim is ineligible or rejected.

MONEY DISCIPLINE. The benefit is only ever computed from stored/served data under a
payment-row lock, reusing the authoritative refund-service helpers
(``remaining_refundable_minor``, ``_cancellation_committed_minor``) — their real
semantics, not copied pseudocode. This service NEVER moves money, never creates a
refund attempt, never touches ``dispatch_attempt``/``initiate_refund``. Demo claims
are terminal (``demo_confirmed``) and never payable.

LOCK ORDER (R1.10, creation variant). protection → cancellation → payment, payment
ALWAYS last. At creation there is no claim row to lock yet, so the PROTECTION row is
the serialization point (locked first); the canonical claim→cancellation→payment
order applies to later operations on an existing claim (payout, Increment 3D).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, ROUND_DOWN
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerCancellationRequest,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import customer_booking_admin_service as booking_svc
from app.services import customer_cancellation_admin_service as ccas
from app.services import customer_refund_service as refund_svc
from app.services import flight_cancellation_policy as cxl_policy
from app.services import zero_cancellation_service as zc_svc
from app.services.payments.base import to_minor

CLAIM_SEQUENCE = "seq_zero_cancellation_claim_number"
#: Claim statuses that still occupy the one-open-claim slot (mirror the model's
#: partial unique index: NOT IN (rejected, expired, benefit_paid)).
OPEN_CLAIM_STATUSES = (
    "detected", "confirmed", "demo_confirmed", "pending_review", "approved",
    "benefit_pending", "benefit_processing",
)
#: Cancellation statuses that count as an open/usable backing request.
OPEN_CANCELLATION_STATUSES = ("requested", "approved", "refund_processing")


class ZeroCancellationClaimError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def next_claim_reference(db: Session) -> str:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(CLAIM_SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerZeroCancellationClaim)) or 0) + 1
    return f"JZCC-{_now():%Y%m%d}-{int(n):06d}"


def _next_cancellation_reference(db: Session) -> str:
    """A backing-cancellation reference in the EXISTING ``CXL-...`` format. On
    PostgreSQL it draws from the SAME sequence the normal cancellation flow uses
    (``ccas.SEQUENCE``), so references never collide; on SQLite (tests) it falls
    back to a count, because ``ccas.next_reference`` is not dialect-aware."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        n = db.scalar(select(func.nextval(ccas.SEQUENCE)))
    else:
        n = (db.scalar(select(func.count()).select_from(CustomerCancellationRequest)) or 0) + 1
    return f"CXL-{_now():%Y%m%d}-{int(n):06d}"


# ---------------------------------------------------------------------------
# Benefit calculation (R1.8 / R1.9 reservation formula, real helper semantics)
# ---------------------------------------------------------------------------
def _floor_benefit(covered_loss_minor: int, rate_pct: Decimal) -> int:
    """Gross benefit = covered loss × rate%, FLOORED to a whole minor unit so
    rounding can only ever reduce a payout (design §R1.6-8)."""
    gross = (Decimal(covered_loss_minor) * rate_pct / Decimal(100)).quantize(
        Decimal(1), rounding=ROUND_DOWN)
    return int(gross)


def calculate_benefit(db: Session, protection: CustomerZeroCancellationProtection,
                      cancellation: CustomerCancellationRequest, *,
                      reason_code: Optional[str] = None) -> dict[str, Any]:
    """Compute the ZC benefit for a protection + backing cancellation.

    Outcomes:
      * ``ineligible``    — a covered claim cannot exist (excluded/uncovered reason,
                            no covered loss, no captured payment, currency mismatch).
      * ``inconclusive``  — a covered loss or final benefit cannot be reliably
                            established yet (live supplier charge unavailable, or the
                            airline refund amount is undecided). NOT payable.
      * ``valid``         — a finalized, reservation-constrained benefit (may be 0 if
                            no headroom remains).

    The reservation (R1.8/R1.9) reuses the refund service's OWN helpers:
      airline_committed   = _cancellation_committed_minor(cancellation_ref)  # succeeded+processing ONLY
      airline_outstanding = max(refund_amount_minor - airline_committed, 0)
      remaining           = remaining_refundable_minor(payment)              # captured - all succeeded+processing
      zc_headroom         = remaining - airline_outstanding
      final_benefit       = MIN(gross, max_benefit, covered_loss, max(zc_headroom, 0))
    """
    snap = dict(protection.coverage_snapshot or {})
    currency = (protection.currency or "INR").upper()
    out: dict[str, Any] = {
        "outcome": "inconclusive", "reason": None, "currency": currency,
        "covered_loss_minor": 0, "gross_benefit_minor": 0,
        "max_benefit_minor": int(protection.max_benefit_minor or 0),
        "remaining_refundable_minor": None, "airline_committed_minor": None,
        "airline_outstanding_minor": None, "zc_headroom_minor": None,
        "final_benefit_minor": 0,
    }

    # Covered reason must be allow-listed and not excluded (never "all reasons").
    covered = snap.get("covered_reasons") or []
    excluded = snap.get("excluded_reasons") or []
    if reason_code is not None:
        if reason_code in excluded or (covered and reason_code not in covered):
            out.update(outcome="ineligible", reason="This cancellation reason is not covered.")
            return out

    # Resolve the single captured payment through the refund service (its guards).
    try:
        ctx = refund_svc._resolve_payment(db, cancellation)
    except refund_svc.RefundError as exc:
        # no captured payment / ambiguous / fully refunded → cannot cover
        out.update(outcome="ineligible" if exc.code in ("no_captured_payment", "no_provider")
                   else "inconclusive", reason=str(exc))
        return out
    if ctx.currency.upper() != currency:
        out.update(outcome="ineligible", reason="Protection and payment currencies differ.")
        return out
    refund_svc._lock_payment(db, ctx)  # payment row FOR UPDATE (last in the order)

    # Covered loss (Eligible Covered Amount = the airline cancellation charge).
    # DEMO: the established demo basis is flight_cancellation_policy.quote. LIVE: an
    # authoritative supplier charge is required and is NOT available → inconclusive.
    if protection.purchase_mode == "demo":
        _product, booking = booking_svc.find_booking(db, protection.booking_ref)
        if booking is None:
            out.update(outcome="inconclusive", reason="Booking not found for covered-loss estimate.")
            return out
        q = cxl_policy.quote(booking)
        covered_loss_minor = to_minor(Decimal(str(q.get("cancellation_charge", 0) or 0)), currency)
    else:
        out.update(outcome="inconclusive",
                   reason="Live supplier cancellation charge is unavailable; covered loss cannot be established.")
        return out
    out["covered_loss_minor"] = covered_loss_minor
    if covered_loss_minor <= 0:
        out.update(outcome="ineligible", reason="This cancellation keeps no charge, so there is no covered loss.")
        return out

    rate = Decimal(str(snap.get("benefit_rate_pct") or protection.benefit_rate_pct or 0))
    gross = _floor_benefit(covered_loss_minor, rate)
    out["gross_benefit_minor"] = gross

    # Airline entitlement must be DECIDED (refund_amount set) to finalize — else fail
    # closed. Pending airline attempts are NOT counted (COMMITTED = succeeded+processing).
    if cancellation.refund_amount is None:
        out.update(outcome="inconclusive",
                   reason="The airline refund amount is undecided; the benefit cannot be finalized yet.")
        return out

    refund_amount_minor = to_minor(Decimal(str(cancellation.refund_amount)), currency)
    airline_committed = refund_svc._cancellation_committed_minor(db, cancellation.cancellation_ref)
    airline_outstanding = max(refund_amount_minor - airline_committed, 0)
    remaining = refund_svc.remaining_refundable_minor(db, ctx)
    zc_headroom = remaining - airline_outstanding
    max_benefit = int(protection.max_benefit_minor or 0)
    final_benefit = min(gross, max_benefit, covered_loss_minor, max(zc_headroom, 0))

    out.update(
        outcome="valid",
        remaining_refundable_minor=remaining,
        airline_committed_minor=airline_committed,
        airline_outstanding_minor=airline_outstanding,
        zc_headroom_minor=zc_headroom,
        final_benefit_minor=int(final_benefit),
    )
    return out


# ---------------------------------------------------------------------------
# Eligibility helpers
# ---------------------------------------------------------------------------
def _lock_owned_protection(db: Session, customer, protection_ref: str) -> CustomerZeroCancellationProtection:
    prot = db.scalar(
        select(CustomerZeroCancellationProtection).where(
            CustomerZeroCancellationProtection.protection_ref == protection_ref,
            CustomerZeroCancellationProtection.customer_id == customer.customer_id,
        ).with_for_update()
    )
    if prot is None:
        raise ZeroCancellationClaimError("not_found", "No such protection.", 404)
    return prot


def _require_active_protection(prot: CustomerZeroCancellationProtection) -> None:
    if prot.product != "flight":
        raise ZeroCancellationClaimError("unsupported_product", "Zero Cancellation covers flights only.", 409)
    status = prot.purchase_status
    if status == "active":
        return
    code = {
        "expired": "protection_expired",
        "cancelled": "protection_cancelled",
        "pending": "protection_inactive",
        "claimed": "protection_already_claimed",
    }.get(status, "protection_inactive")
    raise ZeroCancellationClaimError(code, f"The protection is {status!r}, not active.", 409)


def _open_claim(db: Session, protection_id: int) -> Optional[CustomerZeroCancellationClaim]:
    return db.scalar(
        select(CustomerZeroCancellationClaim).where(
            CustomerZeroCancellationClaim.protection_id == protection_id,
            CustomerZeroCancellationClaim.status.in_(OPEN_CLAIM_STATUSES),
        )
    )


def _find_or_create_cancellation(db: Session, customer, product: str, booking,
                                 reason: Optional[str]) -> tuple[CustomerCancellationRequest, bool]:
    """Reuse an open backing cancellation, or create the SAME row inline (same guard
    + reference as customer_cancellation_admin_service.create_request), within THIS
    transaction so it rolls back with the claim on failure."""
    existing = db.scalar(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.booking_ref == booking.booking_ref,
            CustomerCancellationRequest.status.in_(OPEN_CANCELLATION_STATUSES),
        )
    )
    if existing is not None:
        if existing.customer_id != customer.customer_id:
            raise ZeroCancellationClaimError("not_found", "No such booking.", 404)
        return existing, False
    # Create only when the booking is actually cancellable by the existing policy.
    q = cxl_policy.quote(booking)
    if not q.get("eligible"):
        raise ZeroCancellationClaimError(
            "not_cancellable", q.get("reason") or "This booking cannot be cancelled.", 409)
    row = CustomerCancellationRequest(
        cancellation_ref=_next_cancellation_reference(db),
        customer_id=customer.customer_id,
        product=product,
        booking_ref=booking.booking_ref,
        reason=reason,
        status="requested",
    )
    db.add(row)
    db.flush()
    return row, True


# ---------------------------------------------------------------------------
# Claim creation
# ---------------------------------------------------------------------------
def create_claim(db: Session, customer, protection_ref: str, *,
                 reason_code: str,
                 cancellation_reason: Optional[str] = None,
                 cancellation_type: str = "whole_booking",
                 idempotency_key: Optional[str] = None) -> dict[str, Any]:
    """Create (or idempotently return) a Zero Cancellation claim on an active demo
    protection, linked to exactly one backing cancellation request. Whole-booking
    cancellation only. Atomic: a failure rolls back a newly-created cancellation too."""
    # v1 is whole-booking only — reject every partial form explicitly.
    if cancellation_type != "whole_booking":
        raise ZeroCancellationClaimError(
            "partial_not_supported",
            "Zero Cancellation v1 covers whole-booking cancellation only; per-passenger, "
            "per-segment and partial-itinerary cancellation are not supported.", 400)

    try:
        prot = _lock_owned_protection(db, customer, protection_ref)       # 1. resolve + lock protection
        zc_svc.settle_expiry(db, prot)                                     # 2. lazily expire
        _require_active_protection(prot)                                   # 3. status/expiry guard

        if idempotency_key:                                                # 4a. idempotency key
            prior = db.scalar(
                select(CustomerZeroCancellationClaim).where(
                    CustomerZeroCancellationClaim.customer_id == customer.customer_id,
                    CustomerZeroCancellationClaim.idempotency_key == idempotency_key,
                )
            )
            if prior is not None:
                return _result(prior, "existing")
        open_claim = _open_claim(db, prot.protection_id)                   # 4b. one-open-claim
        if open_claim is not None:
            return _result(open_claim, "existing")

        product, booking = booking_svc.find_booking(db, prot.booking_ref)  # 5. booking + ownership
        if booking is None or getattr(booking, "customer_id", None) != customer.customer_id:
            raise ZeroCancellationClaimError("not_found", "No such booking.", 404)
        if product != "flight" or getattr(booking, "product_type", "") != "flight":
            raise ZeroCancellationClaimError("unsupported_product", "Zero Cancellation covers flights only.", 409)

        cancellation, _created = _find_or_create_cancellation(            # 6. backing cancellation (reuse/create)
            db, customer, product, booking, cancellation_reason)
        cancellation = refund_svc._lock_cancellation(db, cancellation.cancellation_ref)  # order: protection→cancellation

        calc = calculate_benefit(db, prot, cancellation, reason_code=reason_code)        # 7. benefit (payment lock inside)
        if calc["outcome"] == "ineligible":
            raise ZeroCancellationClaimError("ineligible", calc["reason"] or "Not eligible for cover.", 409)

        status = "demo_confirmed" if prot.purchase_mode == "demo" else "pending_review"
        claim = CustomerZeroCancellationClaim(                             # 8. create the claim
            claim_ref=next_claim_reference(db),
            protection_id=prot.protection_id,
            customer_id=customer.customer_id,
            cancellation_ref=cancellation.cancellation_ref,
            status=status,
            cancellation_reason=reason_code,
            covered_loss_minor=int(calc["covered_loss_minor"]),
            requested_benefit_minor=int(calc["gross_benefit_minor"]),
            benefit_minor=int(calc["final_benefit_minor"]),
            cap_minor=int(calc["max_benefit_minor"]),
            currency=prot.currency,
            evidence={
                "outcome": calc["outcome"],
                "reason": calc["reason"],
                "cancellation_type": cancellation_type,
                "covered_loss_minor": int(calc["covered_loss_minor"]),
                "gross_benefit_minor": int(calc["gross_benefit_minor"]),
                "airline_committed_minor": calc["airline_committed_minor"],
                "airline_outstanding_minor": calc["airline_outstanding_minor"],
                "remaining_refundable_minor": calc["remaining_refundable_minor"],
                "zc_headroom_minor": calc["zc_headroom_minor"],
                "demo": prot.purchase_mode == "demo",
            },
            idempotency_key=idempotency_key,
        )
        db.add(claim)
        db.flush()                                                         # 9/10. validate + atomic flush
    except ZeroCancellationClaimError:
        db.rollback()   # discards a newly-created cancellation too — no dangling request
        raise
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            w = db.scalar(
                select(CustomerZeroCancellationClaim).where(
                    CustomerZeroCancellationClaim.customer_id == customer.customer_id,
                    CustomerZeroCancellationClaim.idempotency_key == idempotency_key,
                )
            )
            if w is not None:
                return _result(w, "existing")
        w = _open_claim(db, prot.protection_id)
        if w is not None:
            return _result(w, "existing")
        raise ZeroCancellationClaimError(
            "conflict", "A concurrent Zero Cancellation claim changed this protection; try again.", 409)
    return _result(claim, "created")


def get_owned_claim(db: Session, customer, claim_ref: str) -> Optional[CustomerZeroCancellationClaim]:
    return db.scalar(
        select(CustomerZeroCancellationClaim).where(
            CustomerZeroCancellationClaim.claim_ref == claim_ref,
            CustomerZeroCancellationClaim.customer_id == customer.customer_id,
        )
    )


def _result(claim: CustomerZeroCancellationClaim, outcome: str) -> dict[str, Any]:
    return {
        "outcome": outcome,                       # created | existing
        "claim_ref": claim.claim_ref,
        "protection_id": claim.protection_id,
        "cancellation_ref": claim.cancellation_ref,
        "status": claim.status,
        "demo": bool((claim.evidence or {}).get("demo")) or claim.status == "demo_confirmed",
        "covered_loss_minor": int(claim.covered_loss_minor),
        "benefit_minor": int(claim.benefit_minor),
        "currency": claim.currency,
        "claim": claim,
    }
