"""Price Drop Claim lifecycle — review, approval, rejection, and refund integration.

Increment 4 (Product B). Claims are created by the monitoring engine
(Increment 3) or by ``price_drop_service.create_claim()``.  This service
governs what happens AFTER creation: review, approval/rejection, and
handoff to ``customer_refund_service.initiate_benefit_refund()`` for payout.

DESIGN PRINCIPLES:
  - Reuse the existing refund maker-checker; never create a second refund engine.
  - Benefit amount comes from stored claim data, never from the caller.
  - Integer minor units throughout.
  - Every transition is validated server-side.
  - Every action is audited.
  - Demo claims cannot enter any real payout path.

LIFECYCLE:
  detected → confirmed → pending_review → approved → benefit_pending → benefit_processing → benefit_paid
                                        ↘ rejected

  demo_confirmed → (terminal, no payout possible)

MAKER-CHECKER:
  - The reviewer (who submits the claim for approval) cannot be the person
    who authorises the refund.
  - ``refund.authorize`` is required for the checker step, enforced by the
    existing refund service.
  - Approvals and rejections are audited.
"""
from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal
from typing import Any, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_customer import (
    Customer,
    CustomerBookingPayment,
    CustomerHotelBookingPayment,
    CustomerPackageBookingPayment,
    CustomerPaymentStatus,
    CustomerPriceDropClaim,
    CustomerPriceDropMonitorRun,
    CustomerPriceDropProtection,
    CustomerRefundAttempt,
)
from app.services import customer_refund_service as refund_svc
from app.services import price_drop_service as pds
from app.services import customer_booking_admin_service as booking_service
from app.services.payments.base import to_minor

logger = logging.getLogger(__name__)


class ClaimError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _lock_claim(db: Session, claim_ref: str) -> CustomerPriceDropClaim:
    c = db.execute(
        select(CustomerPriceDropClaim)
        .where(CustomerPriceDropClaim.claim_ref == claim_ref)
        .with_for_update()
    ).scalars().first()
    if c is None:
        raise ClaimError("not_found", "No such price-drop claim.", 404)
    return c


def _has(actor: Any, code: str) -> bool:
    from app.auth.rbac import has_permission
    return has_permission(actor, code)


def _require(actor: Any, code: str) -> None:
    if not _has(actor, code):
        raise ClaimError("forbidden", f"Missing required permission: {code}", 403)


# ---------------------------------------------------------------------------
# Claim validation — all gates checked before approval
# ---------------------------------------------------------------------------
def validate_claim(db: Session, claim: CustomerPriceDropClaim) -> dict[str, Any]:
    """Check every eligibility condition. Returns a dict with ``eligible: bool``
    and ``reasons: list[str]`` for failures."""
    reasons: list[str] = []

    if claim.status == "demo_confirmed":
        reasons.append("Demo claims cannot be approved for payout.")
        return {"eligible": False, "reasons": reasons}

    if claim.status not in ("confirmed", "pending_review"):
        reasons.append(f"Claim status {claim.status!r} is not reviewable.")

    protection = db.get(CustomerPriceDropProtection, claim.protection_id)
    if protection is None:
        reasons.append("Protection no longer exists.")
        return {"eligible": False, "reasons": reasons}

    pds.settle_if_expired(db, protection)
    if protection.purchase_status not in ("active", "claimed"):
        reasons.append(f"Protection is {protection.purchase_status!r}, not active or claimed.")

    if protection.purchase_mode == "demo":
        reasons.append("Demo protection cannot produce a payable claim.")

    if claim.comparison_evidence is None:
        reasons.append("No comparison evidence stored.")
    else:
        ev = claim.comparison_evidence
        cmp = ev.get("comparison", {})
        if not cmp.get("origin") or not cmp.get("destination"):
            reasons.append("Comparison evidence missing route.")
        if not cmp.get("departure_date"):
            reasons.append("Comparison evidence missing departure date.")
        outcome = ev.get("outcome")
        if outcome != "comparable":
            reasons.append(f"Fare comparison outcome is {outcome!r}, not comparable.")

    if claim.benefit_minor <= 0:
        reasons.append("Calculated benefit is zero or negative.")

    if claim.drop_amount_minor <= 0:
        reasons.append("No price drop recorded.")

    # Payment verification
    try:
        product, booking, payments = booking_service.booking_payment_rows(db, protection.booking_ref)
        if booking is None:
            reasons.append("Booking no longer exists.")
        else:
            captured = [p for p in payments
                        if str(getattr(p.status, "value", p.status)) == CustomerPaymentStatus.CAPTURED.value]
            if not captured:
                reasons.append("No captured payment on the booking.")
    except Exception:
        reasons.append("Could not verify booking payment.")

    # Already paid check
    paid = db.execute(
        select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
            CustomerRefundAttempt.price_drop_claim_ref == claim.claim_ref,
            CustomerRefundAttempt.status.in_(("succeeded",)),
        )
    ).scalar() or 0
    if paid >= claim.benefit_minor:
        reasons.append("Claim has already been fully paid.")

    # Remaining refundable amount
    remaining = pds._resolve_payment_remaining_minor(db, protection)
    if remaining is not None and remaining <= 0:
        reasons.append("No remaining refundable amount on the payment.")

    return {"eligible": len(reasons) == 0, "reasons": reasons}


def recalculate_benefit(db: Session, claim: CustomerPriceDropClaim) -> int:
    """Recalculate the eligible benefit from stored data. Never trusts a
    caller-supplied amount. Returns the benefit in minor units."""
    protection = db.get(CustomerPriceDropProtection, claim.protection_id)
    if protection is None:
        return 0

    cfg = pds.settings(db)
    max_benefit = int(cfg.get("max_benefit_minor", 500000))
    raw = int(claim.drop_amount_minor)

    if cfg.get("benefit_mode") == "percentage":
        pct = int(cfg.get("benefit_percentage", 100))
        benefit = (raw * pct) // 100
    else:
        benefit = int(cfg.get("benefit_fixed_minor", 0))

    benefit = min(benefit, raw)
    benefit = min(benefit, max_benefit)
    benefit = max(benefit, 0)

    # Cap by payment remaining
    remaining = pds._resolve_payment_remaining_minor(db, protection)
    if remaining is not None and remaining >= 0:
        benefit = min(benefit, remaining)

    # Cap by already-paid
    paid = db.execute(
        select(func.coalesce(func.sum(CustomerRefundAttempt.amount_minor), 0)).where(
            CustomerRefundAttempt.price_drop_claim_ref == claim.claim_ref,
            CustomerRefundAttempt.status.in_(("succeeded", "processing")),
        )
    ).scalar() or 0
    benefit = max(benefit - int(paid), 0)

    return benefit


# ---------------------------------------------------------------------------
# Submit for review
# ---------------------------------------------------------------------------
def submit_for_review(
    db: Session, claim_ref: str, actor: Any,
) -> CustomerPriceDropClaim:
    """Move a confirmed claim to pending_review. Requires refund.execute."""
    _require(actor, "refund.execute")
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "pending_review":
            db.rollback()
            return claim
        if claim.status not in ("confirmed",):
            raise ClaimError(
                "wrong_state",
                f"Only a confirmed claim can be submitted for review (current: {claim.status!r}).",
                409,
            )
        validation = validate_claim(db, claim)
        if not validation["eligible"]:
            raise ClaimError(
                "ineligible",
                "Claim is not eligible for review: " + "; ".join(validation["reasons"]),
                409,
            )
        claim.status = "pending_review"
        claim.reviewed_by_user_id = getattr(actor, "user_id", None)
        claim.reviewed_at = _now()
        _prot = db.get(CustomerPriceDropProtection, claim.protection_id)
        if _prot:
            from app.services import price_drop_notification_service as _pd_notif
            _pd_notif.notify_claim_submitted(
                db, claim, _prot.booking_ref, claim.customer_id,
                is_demo=(_prot.purchase_mode == "demo"),
            )
        db.commit()
    except ClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Approve
# ---------------------------------------------------------------------------
def approve_claim(
    db: Session, claim_ref: str, actor: Any,
) -> CustomerPriceDropClaim:
    """Approve a pending_review claim for payout. Requires refund.authorize.
    The approver must NOT be the same person who submitted the claim for review
    (maker-checker separation)."""
    _require(actor, "refund.authorize")
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "approved":
            db.rollback()
            return claim
        if claim.status not in ("pending_review",):
            raise ClaimError(
                "wrong_state",
                f"Only a pending_review claim can be approved (current: {claim.status!r}).",
                409,
            )
        # Maker-checker: the person who submitted cannot approve
        actor_id = getattr(actor, "user_id", None)
        if claim.reviewed_by_user_id is not None and claim.reviewed_by_user_id == actor_id:
            raise ClaimError(
                "self_approval",
                "You submitted this claim for review, so a different person must approve it.",
                403,
            )
        # Re-validate before approving
        validation = validate_claim(db, claim)
        if not validation["eligible"]:
            raise ClaimError(
                "ineligible",
                "Claim is no longer eligible: " + "; ".join(validation["reasons"]),
                409,
            )
        # Recalculate benefit from stored data
        recalc = recalculate_benefit(db, claim)
        if recalc <= 0:
            raise ClaimError(
                "zero_benefit",
                "Recalculated benefit is zero — cannot approve.",
                409,
            )
        if recalc != claim.benefit_minor:
            claim.benefit_minor = recalc

        claim.status = "approved"
        claim.approved_by_user_id = actor_id
        claim.approved_at = _now()
        _prot = db.get(CustomerPriceDropProtection, claim.protection_id)
        if _prot:
            from app.services import price_drop_notification_service as _pd_notif
            _pd_notif.notify_claim_approved(
                db, claim, _prot.booking_ref, claim.customer_id,
                claim.benefit_minor, _prot.currency,
                is_demo=(_prot.purchase_mode == "demo"),
            )
        db.commit()
    except ClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Reject
# ---------------------------------------------------------------------------
def reject_claim(
    db: Session, claim_ref: str, actor: Any, *, reason: str,
) -> CustomerPriceDropClaim:
    """Reject a claim. Requires refund.execute or refund.authorize.
    Reason is mandatory."""
    if not _has(actor, "refund.execute") and not _has(actor, "refund.authorize"):
        raise ClaimError("forbidden", "Missing required permission: refund.execute or refund.authorize", 403)
    reason = (reason or "").strip()
    if not reason:
        raise ClaimError("reason_required", "A rejection reason is mandatory.", 400)
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "rejected":
            db.rollback()
            return claim
        if claim.status in ("benefit_paid",):
            raise ClaimError(
                "wrong_state",
                "An already-paid claim cannot be rejected.",
                409,
            )
        if claim.status in ("benefit_processing",):
            raise ClaimError(
                "wrong_state",
                "A claim with an in-progress refund cannot be rejected until the refund resolves.",
                409,
            )
        claim.status = "rejected"
        claim.rejection_reason = reason[:500]
        claim.reviewed_by_user_id = claim.reviewed_by_user_id or getattr(actor, "user_id", None)
        claim.reviewed_at = claim.reviewed_at or _now()
        _prot = db.get(CustomerPriceDropProtection, claim.protection_id)
        if _prot:
            from app.services import price_drop_notification_service as _pd_notif
            _pd_notif.notify_claim_rejected(
                db, claim, _prot.booking_ref, claim.customer_id,
                claim.rejection_reason,
                is_demo=(_prot.purchase_mode == "demo"),
            )
        db.commit()
    except ClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Initiate benefit refund (delegates to existing refund service)
# ---------------------------------------------------------------------------
def initiate_payout(
    db: Session, claim_ref: str, actor: Any, *, audit=None,
) -> tuple[CustomerRefundAttempt, str]:
    """Initiate a benefit refund for an approved claim. Uses the existing
    refund maker-checker — this is NOT a second refund engine.

    The claim must be in 'approved' status. Moves it to 'benefit_pending'
    then delegates to the existing initiate_benefit_refund."""
    _require(actor, "refund.execute")
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status not in ("approved",):
            raise ClaimError(
                "wrong_state",
                f"Payout can only be initiated for an approved claim (current: {claim.status!r}).",
                409,
            )
        claim.status = "benefit_pending"
        claim.refund_initiated_at = _now()
        _prot = db.get(CustomerPriceDropProtection, claim.protection_id)
        if _prot:
            from app.services import price_drop_notification_service as _pd_notif
            _pd_notif.notify_refund_processing(
                db, claim, _prot.booking_ref, claim.customer_id,
                claim.benefit_minor, _prot.currency,
                is_demo=(_prot.purchase_mode == "demo"),
            )
        db.commit()
    except ClaimError:
        db.rollback()
        raise
    return refund_svc.initiate_benefit_refund(db, claim_ref, actor, audit=audit)


# ---------------------------------------------------------------------------
# Claim queries (read-only)
# ---------------------------------------------------------------------------
def get_claim(db: Session, claim_ref: str) -> CustomerPriceDropClaim | None:
    return db.execute(
        select(CustomerPriceDropClaim)
        .where(CustomerPriceDropClaim.claim_ref == claim_ref)
    ).scalars().first()


def get_claim_detail(db: Session, claim_ref: str) -> dict[str, Any] | None:
    """Full claim detail including protection, evidence, and refund attempts."""
    claim = get_claim(db, claim_ref)
    if claim is None:
        return None

    protection = db.get(CustomerPriceDropProtection, claim.protection_id)
    runs = db.execute(
        select(CustomerPriceDropMonitorRun)
        .where(CustomerPriceDropMonitorRun.protection_id == claim.protection_id)
        .order_by(CustomerPriceDropMonitorRun.started_at.desc())
        .limit(10)
    ).scalars().all()

    attempts = db.execute(
        select(CustomerRefundAttempt)
        .where(CustomerRefundAttempt.price_drop_claim_ref == claim.claim_ref)
        .order_by(CustomerRefundAttempt.attempt_number)
    ).scalars().all()

    validation = validate_claim(db, claim)

    return {
        "claim_ref": claim.claim_ref,
        "status": claim.status,
        "protection_ref": protection.protection_ref if protection else None,
        "booking_ref": protection.booking_ref if protection else None,
        "customer_id": claim.customer_id,
        "comparison_fare_minor": claim.comparison_fare_minor,
        "drop_amount_minor": claim.drop_amount_minor,
        "benefit_minor": claim.benefit_minor,
        "comparison_evidence": claim.comparison_evidence,
        "comparison_at": claim.comparison_at,
        "comparison_route": claim.comparison_route,
        "comparison_travel_date": claim.comparison_travel_date,
        "comparison_journey_type": claim.comparison_journey_type,
        "comparison_cabin": claim.comparison_cabin,
        "reviewed_by_user_id": claim.reviewed_by_user_id,
        "reviewed_at": claim.reviewed_at,
        "approved_by_user_id": claim.approved_by_user_id,
        "approved_at": claim.approved_at,
        "rejection_reason": claim.rejection_reason,
        "refund_initiated_at": claim.refund_initiated_at,
        "paid_at": claim.paid_at,
        "created_at": claim.created_at,
        "updated_at": claim.updated_at,
        "protection": {
            "protection_ref": protection.protection_ref,
            "booking_ref": protection.booking_ref,
            "purchase_mode": protection.purchase_mode,
            "purchase_status": protection.purchase_status,
            "original_fare_minor": protection.original_fare_minor,
            "max_benefit_minor": protection.max_benefit_minor,
            "currency": protection.currency,
            "expires_at": protection.expires_at,
        } if protection else None,
        "validation": validation,
        "refund_attempts": [
            {
                "attempt_id": a.refund_attempt_id,
                "attempt_number": a.attempt_number,
                "status": a.status,
                "amount_minor": a.amount_minor,
                "currency": a.currency,
                "provider": a.provider,
                "provider_refund_id": a.provider_refund_id,
                "failure_reason": a.failure_reason,
                "is_manual": a.is_manual,
                "initiated_by_user_id": a.initiated_by_user_id,
                "approved_by_user_id": a.approved_by_user_id,
                "created_at": a.created_at,
                "completed_at": a.completed_at,
            }
            for a in attempts
        ],
        "monitor_runs": [
            {
                "run_id": r.run_id,
                "status": r.status,
                "outcome": getattr(r, "outcome", None),
                "fare_found_minor": r.fare_found_minor,
                "fare_equivalent": r.fare_equivalent,
                "drop_detected": r.drop_detected,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
            }
            for r in runs
        ],
    }


def list_claims(
    db: Session, *,
    customer_id: int | None = None,
    status: str | None = None,
    protection_ref: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[dict[str, Any]], int]:
    """Paginated claim listing with optional filters."""
    base = select(CustomerPriceDropClaim)
    count_base = select(func.count()).select_from(CustomerPriceDropClaim)

    if customer_id is not None:
        base = base.where(CustomerPriceDropClaim.customer_id == customer_id)
        count_base = count_base.where(CustomerPriceDropClaim.customer_id == customer_id)
    if status is not None:
        base = base.where(CustomerPriceDropClaim.status == status)
        count_base = count_base.where(CustomerPriceDropClaim.status == status)
    if protection_ref is not None:
        prot = db.execute(
            select(CustomerPriceDropProtection.protection_id)
            .where(CustomerPriceDropProtection.protection_ref == protection_ref)
        ).scalar()
        if prot is not None:
            base = base.where(CustomerPriceDropClaim.protection_id == prot)
            count_base = count_base.where(CustomerPriceDropClaim.protection_id == prot)
        else:
            return [], 0

    total = int(db.execute(count_base).scalar() or 0)
    offset = (max(page, 1) - 1) * page_size
    rows = db.execute(
        base.order_by(CustomerPriceDropClaim.created_at.desc())
        .offset(offset).limit(page_size)
    ).scalars().all()

    items = []
    for c in rows:
        prot = db.get(CustomerPriceDropProtection, c.protection_id)
        items.append({
            "claim_ref": c.claim_ref,
            "status": c.status,
            "customer_id": c.customer_id,
            "protection_ref": prot.protection_ref if prot else None,
            "booking_ref": prot.booking_ref if prot else None,
            "drop_amount_minor": c.drop_amount_minor,
            "benefit_minor": c.benefit_minor,
            "comparison_at": c.comparison_at,
            "reviewed_at": c.reviewed_at,
            "approved_at": c.approved_at,
            "rejection_reason": c.rejection_reason,
            "created_at": c.created_at,
        })
    return items, total


def claim_history(db: Session, claim_ref: str) -> list[dict[str, Any]]:
    """Audit-style history of a claim's refund attempts."""
    attempts = db.execute(
        select(CustomerRefundAttempt)
        .where(CustomerRefundAttempt.price_drop_claim_ref == claim_ref)
        .order_by(CustomerRefundAttempt.created_at)
    ).scalars().all()
    return [
        {
            "attempt_id": a.refund_attempt_id,
            "attempt_number": a.attempt_number,
            "status": a.status,
            "amount_minor": a.amount_minor,
            "provider": a.provider,
            "provider_refund_id": a.provider_refund_id,
            "provider_status": a.provider_status,
            "failure_reason": a.failure_reason,
            "is_manual": a.is_manual,
            "initiated_by_user_id": a.initiated_by_user_id,
            "approved_by_user_id": a.approved_by_user_id,
            "completed_by_user_id": a.completed_by_user_id,
            "created_at": a.created_at,
            "completed_at": a.completed_at,
        }
        for a in attempts
    ]
