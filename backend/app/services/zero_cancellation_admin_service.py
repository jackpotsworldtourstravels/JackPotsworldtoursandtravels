"""Zero Cancellation — Product C: ADMIN claim review & approval (Increment 3C).

SCOPE (THIS INCREMENT ONLY). The admin side of the Zero Cancellation claim
lifecycle: list/filter claims, read a claim in full for review, and run the
TWO-PERSON maker-checker decision — a reviewer submits the claim for approval
and a DIFFERENT admin approves or rejects it. Nothing else.

EXPLICITLY NOT HERE (later increments): payout initiation, refund execution or
authorization, any ``CustomerRefundAttempt`` creation, any payment-provider
call, notifications, routers, UI, and any migration. Approval records a decision
and a server-recomputed benefit amount; it moves NO money.

WHY A SEPARATE MODULE. The accepted Increment-3B claim-creation service
(``zero_cancellation_claim_service``) is left byte-for-byte unchanged; this
module only reads it (``calculate_benefit`` is the single authoritative benefit
engine — never re-implemented here) and the shared refund-service lock helpers.

LIFECYCLE THIS SERVICE GOVERNS (works with how 3B creates claims)::

    (customer creates)                      admin maker            admin checker
    live  → pending_review  ──submit_for_review──▶ pending_review ──approve_claim──▶ approved
    demo  → demo_confirmed  (terminal — never reviewable, never payable)
                              │
                              └────────── reject_claim ──────────▶ rejected

  A LIVE claim arrives already in ``pending_review`` with ``reviewed_by_user_id``
  NULL. ``submit_for_review`` is the maker's review: it revalidates, records the
  reviewer, and refreshes the server-computed benefit. ``approve_claim`` is the
  checker's decision: it REQUIRES a recorded reviewer, refuses the SAME person
  (``self_approval``), re-validates, and refuses to approve a STALE benefit
  (``benefit_changed``) rather than silently paying an out-of-date figure.

MAKER-CHECKER IS ENFORCED IN THIS SERVICE LAYER, not merely in the UI:
  * review needs ``refund.execute``; approval/rejection needs ``refund.authorize``
    (rejection accepts either) — the same codes Product B uses;
  * the approver must differ from the recorded reviewer;
  * the actor identity comes only from the authenticated admin passed in — no
    caller-supplied id is ever trusted.

FINANCIAL SAFETY. Approval is NOT a payout. The benefit is always recomputed
server-side from stored data through ``calculate_benefit`` (which itself caps by
the configured max, the covered loss, and the reservation headroom under a
payment-row lock); demo claims are refused; a live claim whose covered loss
cannot be established authoritatively is ``inconclusive`` and is NEVER approved.

LOCK ORDER (R1.10): claim → cancellation → payment, payment always last. The
decision paths take ``_lock_claim`` then ``refund_svc._lock_cancellation`` before
``calculate_benefit`` acquires the payment ``FOR UPDATE``.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_customer import (
    CustomerCancellationRequest,
    CustomerRefundAttempt,
    CustomerZeroCancellationClaim,
    CustomerZeroCancellationProtection,
)
from app.services import customer_refund_service as refund_svc
from app.services import zero_cancellation_claim_service as claim_svc
from app.services import zero_cancellation_service as zc_svc
from app.services.zero_cancellation_claim_service import ZeroCancellationClaimError

#: Statuses a claim may legitimately be reviewed/approved from. A customer-created
#: LIVE claim is ``pending_review``; ``detected``/``confirmed`` are admitted for
#: completeness (no 3B path produces them today) so the maker step is total.
REVIEWABLE_STATUSES = ("detected", "confirmed", "pending_review")
#: Statuses from which a reject is refused — the claim is already in or past the
#: (out-of-scope) payout pipeline and must resolve there, not be rejected here.
PAYOUT_PIPELINE_STATUSES = ("benefit_pending", "benefit_processing", "benefit_paid")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


# ---------------------------------------------------------------------------
# RBAC (same shape as price_drop_claim_service so it is patchable in tests)
# ---------------------------------------------------------------------------
def _has(actor: Any, code: str) -> bool:
    from app.auth.rbac import has_permission
    return has_permission(actor, code)


def _require(actor: Any, code: str) -> None:
    if not _has(actor, code):
        raise ZeroCancellationClaimError("forbidden", f"Missing required permission: {code}", 403)


def _actor_id(actor: Any) -> Optional[int]:
    """The authenticated admin's id — the ONLY trusted source of actor identity."""
    return getattr(actor, "user_id", None)


# ---------------------------------------------------------------------------
# Lookups / locking
# ---------------------------------------------------------------------------
def _lock_claim(db: Session, claim_ref: str) -> CustomerZeroCancellationClaim:
    claim = db.scalar(
        select(CustomerZeroCancellationClaim)
        .where(CustomerZeroCancellationClaim.claim_ref == claim_ref)
        .with_for_update()
    )
    if claim is None:
        raise ZeroCancellationClaimError("not_found", "No such Zero Cancellation claim.", 404)
    return claim


def get_claim(db: Session, claim_ref: str) -> Optional[CustomerZeroCancellationClaim]:
    return db.scalar(
        select(CustomerZeroCancellationClaim).where(
            CustomerZeroCancellationClaim.claim_ref == claim_ref)
    )


def _cancellation(db: Session, cancellation_ref: str) -> Optional[CustomerCancellationRequest]:
    return db.scalar(
        select(CustomerCancellationRequest).where(
            CustomerCancellationRequest.cancellation_ref == cancellation_ref)
    )


# ---------------------------------------------------------------------------
# Append-only decision history (within the supported schema — evidence JSONB).
# No separate history table exists (design §7 derives history from audit log +
# refund attempts + status columns); the DB-level B2C admin audit row is written
# by the router, following the Product B pattern.
# ---------------------------------------------------------------------------
def _record_decision(claim: CustomerZeroCancellationClaim, *, action: str, actor_id: Optional[int],
                     from_status: str, to_status: str, reason: Optional[str] = None,
                     benefit_minor: Optional[int] = None) -> None:
    """Append (never rewrite) one decision entry to ``evidence['decisions']``.

    Reassigns ``evidence`` with a fresh dict so SQLAlchemy tracks the change on a
    plain JSON(B) column (no MutableDict needed)."""
    ev = dict(claim.evidence or {})
    history = list(ev.get("decisions") or [])
    history.append({
        "action": action,
        "actor_id": actor_id,
        "at": _now().isoformat(),
        "from_status": from_status,
        "to_status": to_status,
        "reason": reason,
        "benefit_minor": benefit_minor,
    })
    ev["decisions"] = history
    claim.evidence = ev


# ---------------------------------------------------------------------------
# Validation — every review gate, with a fresh server-side benefit recompute.
# ---------------------------------------------------------------------------
def validate_claim(db: Session, claim: CustomerZeroCancellationClaim) -> dict[str, Any]:
    """Re-check every eligibility condition for review/approval and recompute the
    benefit from stored data. Returns ``{eligible, reasons, benefit, recompute}``.

    Never trusts a caller-supplied amount: the benefit is whatever
    ``calculate_benefit`` derives now, capped by the model and the reservation."""
    reasons: list[str] = []

    if claim.status == "demo_confirmed":
        return {"eligible": False, "reasons": ["Demo claims cannot be approved for payout."],
                "benefit": 0, "recompute": None}
    if claim.status not in REVIEWABLE_STATUSES:
        reasons.append(f"Claim status {claim.status!r} is not reviewable.")

    protection = db.get(CustomerZeroCancellationProtection, claim.protection_id)
    if protection is None:
        return {"eligible": False, "reasons": reasons + ["Protection no longer exists."],
                "benefit": 0, "recompute": None}

    zc_svc.settle_expiry(db, protection)
    if protection.purchase_status not in ("active", "claimed"):
        reasons.append(f"Protection is {protection.purchase_status!r}, not active or claimed.")
    if protection.purchase_mode == "demo":
        reasons.append("Demo protection cannot produce a payable claim.")

    if (claim.currency or "").upper() != (protection.currency or "").upper():
        reasons.append("Claim and protection currencies differ.")

    cancellation = _cancellation(db, claim.cancellation_ref)
    if cancellation is None:
        return {"eligible": False, "reasons": reasons + ["Backing cancellation request no longer exists."],
                "benefit": 0, "recompute": None}

    # Authoritative, server-side recompute (payment row locked inside).
    calc = claim_svc.calculate_benefit(db, protection, cancellation,
                                       reason_code=claim.cancellation_reason)
    outcome = calc.get("outcome")
    if outcome == "ineligible":
        reasons.append("Claim is not eligible for cover: " + (calc.get("reason") or "not covered."))
    elif outcome == "inconclusive":
        reasons.append("Benefit cannot be finalized: " + (calc.get("reason") or "covered loss unavailable."))
    benefit = int(calc.get("final_benefit_minor") or 0)
    if outcome == "valid" and benefit <= 0:
        reasons.append("Calculated benefit is zero.")

    return {"eligible": len(reasons) == 0, "reasons": reasons, "benefit": benefit, "recompute": calc}


# ---------------------------------------------------------------------------
# Maker — submit for review
# ---------------------------------------------------------------------------
def submit_for_review(db: Session, claim_ref: str, actor: Any) -> CustomerZeroCancellationClaim:
    """Reviewer (maker) step. Requires ``refund.execute``. Revalidates the claim,
    records the reviewer, and refreshes the server-computed benefit. Idempotent
    once reviewed. Never flips the recorded reviewer, so the maker-checker split
    is preserved."""
    _require(actor, "refund.execute")
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status not in REVIEWABLE_STATUSES:
            raise ZeroCancellationClaimError(
                "wrong_state",
                f"Only a reviewable claim can be submitted for approval (current: {claim.status!r}).", 409)

        # Preserve claim → cancellation → payment lock order before recompute.
        refund_svc._lock_cancellation(db, claim.cancellation_ref)
        validation = validate_claim(db, claim)
        if not validation["eligible"]:
            raise ZeroCancellationClaimError(
                "ineligible", "Claim is not eligible for review: " + "; ".join(validation["reasons"]), 409)

        from_status = claim.status
        calc = validation["recompute"]
        claim.covered_loss_minor = int(calc["covered_loss_minor"])
        claim.benefit_minor = int(validation["benefit"])      # recomputed, never caller-supplied
        if claim.reviewed_by_user_id is None:                 # set the maker once
            claim.reviewed_by_user_id = _actor_id(actor)
        claim.reviewed_at = _now()
        claim.status = "pending_review"
        _record_decision(claim, action="submit_review", actor_id=_actor_id(actor),
                          from_status=from_status, to_status="pending_review",
                          benefit_minor=claim.benefit_minor)
        db.commit()
    except ZeroCancellationClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Checker — approve
# ---------------------------------------------------------------------------
def approve_claim(db: Session, claim_ref: str, actor: Any) -> CustomerZeroCancellationClaim:
    """Checker step. Requires ``refund.authorize``. Enforces maker-checker (a
    recorded reviewer who is NOT the approver), re-validates, and refuses to
    approve a STALE benefit. Approval records a decision only — it is NOT a
    payout."""
    _require(actor, "refund.authorize")
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "approved":
            db.rollback()
            return claim
        if claim.status != "pending_review":
            raise ZeroCancellationClaimError(
                "wrong_state",
                f"Only a pending_review claim can be approved (current: {claim.status!r}).", 409)

        # Maker-checker: a reviewer must have reviewed it, and must not be the approver.
        actor_id = _actor_id(actor)
        if claim.reviewed_by_user_id is None:
            raise ZeroCancellationClaimError(
                "review_required",
                "This claim has not been reviewed; a reviewer must submit it before approval.", 409)
        if claim.reviewed_by_user_id == actor_id:
            raise ZeroCancellationClaimError(
                "self_approval",
                "You reviewed this claim, so a different person must approve it.", 403)

        # Preserve lock order, then re-validate + recompute.
        refund_svc._lock_cancellation(db, claim.cancellation_ref)
        validation = validate_claim(db, claim)
        if not validation["eligible"]:
            raise ZeroCancellationClaimError(
                "ineligible", "Claim is no longer eligible: " + "; ".join(validation["reasons"]), 409)

        recomputed = int(validation["benefit"])
        if recomputed <= 0:
            raise ZeroCancellationClaimError(
                "zero_benefit", "Recalculated benefit is zero — cannot approve.", 409)
        # Do NOT silently approve a stale benefit: if the figure the reviewer saw
        # no longer matches a fresh recompute (e.g. the airline refund amount or
        # covered loss moved), return it for re-review instead of approving.
        if recomputed != int(claim.benefit_minor):
            raise ZeroCancellationClaimError(
                "benefit_changed",
                "The benefit changed since review "
                f"(reviewed {int(claim.benefit_minor)}, now {recomputed}); re-review before approval.", 409)

        claim.approved_by_user_id = actor_id
        claim.approved_at = _now()
        claim.status = "approved"
        _record_decision(claim, action="approve", actor_id=actor_id,
                          from_status="pending_review", to_status="approved",
                          benefit_minor=claim.benefit_minor)
        db.commit()
    except ZeroCancellationClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Reject (reviewer or checker)
# ---------------------------------------------------------------------------
def reject_claim(db: Session, claim_ref: str, actor: Any, *, reason: str) -> CustomerZeroCancellationClaim:
    """Reject a claim with a mandatory reason. Requires ``refund.execute`` OR
    ``refund.authorize``. Refused once the claim is in/through the payout
    pipeline."""
    if not _has(actor, "refund.execute") and not _has(actor, "refund.authorize"):
        raise ZeroCancellationClaimError(
            "forbidden", "Missing required permission: refund.execute or refund.authorize", 403)
    reason = (reason or "").strip()
    if not reason:
        raise ZeroCancellationClaimError("reason_required", "A rejection reason is mandatory.", 400)
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "rejected":
            db.rollback()
            return claim
        # An APPROVED claim is not rejected here: approval is a recorded decision,
        # so undoing it goes through reverse_approval() (refund.authorize + a
        # distinct reversal event), closing the 3C audit gap.
        if claim.status == "approved":
            raise ZeroCancellationClaimError(
                "wrong_state",
                "An approved claim cannot be rejected directly; use the approval-reversal action.", 409)
        if claim.status in PAYOUT_PIPELINE_STATUSES:
            raise ZeroCancellationClaimError(
                "wrong_state",
                f"A claim in {claim.status!r} cannot be rejected; resolve the refund first.", 409)
        if claim.status not in REVIEWABLE_STATUSES:
            raise ZeroCancellationClaimError(
                "wrong_state", f"A {claim.status!r} claim cannot be rejected.", 409)

        from_status = claim.status
        claim.status = "rejected"
        claim.rejection_reason = reason[:500]
        if claim.reviewed_by_user_id is None:
            claim.reviewed_by_user_id = _actor_id(actor)
        claim.reviewed_at = claim.reviewed_at or _now()
        _record_decision(claim, action="reject", actor_id=_actor_id(actor),
                          from_status=from_status, to_status="rejected", reason=claim.rejection_reason)
        db.commit()
    except ZeroCancellationClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Payout lifecycle (Increment 3D) — reservation acquisition + reversal
# ---------------------------------------------------------------------------
def initiate_payout(db: Session, claim_ref: str, actor: Any, *, audit=None):
    """Maker payout initiation (``refund.execute``) for an APPROVED claim.

    Acquires the DURABLE RESERVATION — a ``pending`` ZC ``CustomerRefundAttempt``
    created through the shared refund maker-checker
    (:func:`customer_refund_service.initiate_zero_cancellation_benefit_refund`),
    which recomputes the benefit, carves out the airline's reserved slice and
    enforces the captured-payment ceiling under the claim→cancellation→payment
    locks. This does NOT dispatch money or mark the claim paid: a DIFFERENT admin
    with ``refund.authorize`` releases the attempt via the existing
    ``authorize_refund`` (two independent maker-checker gates). Returns
    ``(attempt, outcome)``."""
    _require(actor, "refund.execute")
    attempt, outcome = refund_svc.initiate_zero_cancellation_benefit_refund(
        db, claim_ref, actor, audit=audit)
    if outcome != "existing":
        claim = get_claim(db, claim_ref)
        if claim is not None:
            _record_decision(claim, action="payout_initiated", actor_id=_actor_id(actor),
                             from_status="approved", to_status=claim.status,
                             benefit_minor=int(attempt.amount_minor))
            db.commit()
    return attempt, outcome


def reverse_approval(db: Session, claim_ref: str, actor: Any, *, reason: str) -> CustomerZeroCancellationClaim:
    """Sanctioned pre-payout reversal of an APPROVED claim (design §9 / 3C audit).

    Requires ``refund.authorize`` — a higher bar than a plain reject, because it
    undoes an authorised decision. Allowed ONLY from ``approved``: once payout is
    initiated (``benefit_pending``/``benefit_processing``/``benefit_paid``, or any
    ZC refund attempt is pending/processing/succeeded) it is refused, because that
    crosses the point where reversal is unsafe. The original approval record
    (``approved_by_user_id``/``approved_at``) is PRESERVED; a DISTINCT
    ``reverse_approval`` event is appended; the claim moves to ``rejected`` (which
    frees the one-open-claim slot for a corrected resubmission)."""
    _require(actor, "refund.authorize")
    reason = (reason or "").strip()
    if not reason:
        raise ZeroCancellationClaimError("reason_required", "A reversal reason is mandatory.", 400)
    try:
        claim = _lock_claim(db, claim_ref)
        if claim.status == "rejected":
            db.rollback()
            return claim
        if claim.status != "approved":
            raise ZeroCancellationClaimError(
                "wrong_state",
                f"Only an approved, not-yet-paid claim can be reversed (current: {claim.status!r}).", 409)
        # Defence in depth: refuse if any reservation/payout attempt exists.
        in_flight = db.scalar(
            select(func.count()).select_from(CustomerRefundAttempt).where(
                CustomerRefundAttempt.zero_cancellation_claim_ref == claim_ref,
                CustomerRefundAttempt.status.in_(("pending", "processing", "succeeded")),
            )
        ) or 0
        if in_flight:
            raise ZeroCancellationClaimError(
                "wrong_state", "A payout attempt exists for this claim; reversal is unsafe.", 409)
        claim.status = "rejected"
        claim.rejection_reason = reason[:500]          # approved_by/approved_at are NOT cleared
        _record_decision(claim, action="reverse_approval", actor_id=_actor_id(actor),
                         from_status="approved", to_status="rejected", reason=claim.rejection_reason)
        db.commit()
    except ZeroCancellationClaimError:
        db.rollback()
        raise
    return claim


# ---------------------------------------------------------------------------
# Read-only desk queries
# ---------------------------------------------------------------------------
def _refund_attempts(db: Session, claim_ref: str) -> list[CustomerRefundAttempt]:
    return list(db.scalars(
        select(CustomerRefundAttempt)
        .where(CustomerRefundAttempt.zero_cancellation_claim_ref == claim_ref)
        .order_by(CustomerRefundAttempt.attempt_number)
    ).all())


def get_claim_detail(db: Session, claim_ref: str) -> Optional[dict[str, Any]]:
    """Full claim view for admin review: claim + protection + backing
    cancellation + a fresh benefit recompute + any (out-of-scope) refund attempts
    + the append-only decision history."""
    claim = get_claim(db, claim_ref)
    if claim is None:
        return None
    protection = db.get(CustomerZeroCancellationProtection, claim.protection_id)
    cancellation = _cancellation(db, claim.cancellation_ref)
    validation = validate_claim(db, claim)
    attempts = _refund_attempts(db, claim_ref)
    ev = dict(claim.evidence or {})
    return {
        "claim_ref": claim.claim_ref,
        "status": claim.status,
        "customer_id": claim.customer_id,
        "protection_id": claim.protection_id,
        "protection_ref": protection.protection_ref if protection else None,
        "booking_ref": protection.booking_ref if protection else None,
        "cancellation_ref": claim.cancellation_ref,
        "cancellation_status": cancellation.status if cancellation else None,
        "cancellation_refund_amount": (str(cancellation.refund_amount)
                                       if cancellation and cancellation.refund_amount is not None else None),
        "cancellation_reason": claim.cancellation_reason,
        "covered_loss_minor": claim.covered_loss_minor,
        "requested_benefit_minor": claim.requested_benefit_minor,
        "benefit_minor": claim.benefit_minor,
        "cap_minor": claim.cap_minor,
        "currency": claim.currency,
        "evidence": ev,
        "decisions": ev.get("decisions") or [],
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
            "max_benefit_minor": protection.max_benefit_minor,
            "benefit_rate_pct": (str(protection.benefit_rate_pct)
                                 if protection.benefit_rate_pct is not None else None),
            "currency": protection.currency,
            "coverage_snapshot": protection.coverage_snapshot,
            "expires_at": protection.expires_at,
        } if protection else None,
        "validation": {"eligible": validation["eligible"], "reasons": validation["reasons"],
                       "recomputed_benefit_minor": validation["benefit"]},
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
                "initiated_by_user_id": a.initiated_by_user_id,
                "approved_by_user_id": a.approved_by_user_id,
                "created_at": a.created_at,
                "completed_at": a.completed_at,
            }
            for a in attempts
        ],
    }


def list_claims(db: Session, *, customer_id: Optional[int] = None, status: Optional[str] = None,
                protection_ref: Optional[str] = None, page: int = 1,
                page_size: int = 25) -> tuple[list[dict[str, Any]], int]:
    """Paginated, filterable claims queue for the admin desk."""
    base = select(CustomerZeroCancellationClaim)
    count_base = select(func.count()).select_from(CustomerZeroCancellationClaim)
    if customer_id is not None:
        base = base.where(CustomerZeroCancellationClaim.customer_id == customer_id)
        count_base = count_base.where(CustomerZeroCancellationClaim.customer_id == customer_id)
    if status is not None:
        base = base.where(CustomerZeroCancellationClaim.status == status)
        count_base = count_base.where(CustomerZeroCancellationClaim.status == status)
    if protection_ref is not None:
        prot_id = db.scalar(
            select(CustomerZeroCancellationProtection.protection_id)
            .where(CustomerZeroCancellationProtection.protection_ref == protection_ref))
        if prot_id is None:
            return [], 0
        base = base.where(CustomerZeroCancellationClaim.protection_id == prot_id)
        count_base = count_base.where(CustomerZeroCancellationClaim.protection_id == prot_id)

    total = int(db.scalar(count_base) or 0)
    offset = (max(page, 1) - 1) * page_size
    rows = list(db.scalars(
        base.order_by(CustomerZeroCancellationClaim.created_at.desc())
        .offset(offset).limit(page_size)
    ).all())

    items = []
    for c in rows:
        prot = db.get(CustomerZeroCancellationProtection, c.protection_id)
        items.append({
            "claim_ref": c.claim_ref,
            "status": c.status,
            "customer_id": c.customer_id,
            "protection_ref": prot.protection_ref if prot else None,
            "booking_ref": prot.booking_ref if prot else None,
            "cancellation_ref": c.cancellation_ref,
            "cancellation_reason": c.cancellation_reason,
            "covered_loss_minor": c.covered_loss_minor,
            "benefit_minor": c.benefit_minor,
            "currency": c.currency,
            "reviewed_by_user_id": c.reviewed_by_user_id,
            "reviewed_at": c.reviewed_at,
            "approved_by_user_id": c.approved_by_user_id,
            "approved_at": c.approved_at,
            "rejection_reason": c.rejection_reason,
            "created_at": c.created_at,
        })
    return items, total


def claim_history(db: Session, claim_ref: str) -> dict[str, Any]:
    """Audit-style history for a claim: the append-only decision log plus any
    (out-of-scope, later-increment) refund attempts anchored on this claim."""
    claim = get_claim(db, claim_ref)
    if claim is None:
        raise ZeroCancellationClaimError("not_found", "No such Zero Cancellation claim.", 404)
    decisions = list((claim.evidence or {}).get("decisions") or [])
    attempts = _refund_attempts(db, claim_ref)
    return {
        "claim_ref": claim_ref,
        "decisions": decisions,
        "refund_attempts": [
            {
                "attempt_id": a.refund_attempt_id,
                "attempt_number": a.attempt_number,
                "status": a.status,
                "amount_minor": a.amount_minor,
                "provider": a.provider,
                "provider_refund_id": a.provider_refund_id,
                "failure_reason": a.failure_reason,
                "initiated_by_user_id": a.initiated_by_user_id,
                "approved_by_user_id": a.approved_by_user_id,
                "created_at": a.created_at,
                "completed_at": a.completed_at,
            }
            for a in attempts
        ],
    }
