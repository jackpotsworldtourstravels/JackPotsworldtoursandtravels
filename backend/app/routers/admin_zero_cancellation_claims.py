"""Admin endpoints for Zero Cancellation claims — ``/api/admin/zero-cancellation-claims/*``.

Increment 3D (Product C): claim review, maker-checker approval/rejection, the
sanctioned pre-payout reversal, and payout initiation (the DURABLE RESERVATION).
Follows the SAME RBAC, audit and response conventions as
``admin_price_drop_claims`` — no new scope is introduced.

  refund.view               GET  .../claims                      (list)
  refund.view               GET  .../claims/{ref}                (detail + recompute + evidence)
  refund.view               GET  .../claims/{ref}/history        (decision log + refund attempts)
  refund.execute            POST .../claims/{ref}/submit-review   (maker submits for approval)
  refund.authorize          POST .../claims/{ref}/approve         (independent checker approves)
  refund.execute|authorize  POST .../claims/{ref}/reject          (reject with reason, pre-approval)
  refund.authorize          POST .../claims/{ref}/reverse         (sanctioned reversal of an approved claim)
  refund.execute            POST .../claims/{ref}/payout          (maker: acquire reservation / benefit refund)

The checker RELEASE of the payout reservation reuses the EXISTING refund
maker-checker (``authorize_refund`` on the attempt, refund.authorize, authoriser
≠ initiator) via the refunds router — this router never dispatches money itself.

Every write records an immutable ``CustomerAdminAuditLog`` row through
``customer_admin_audit_service``; the payout-success audit uses the success-hook
(Approach C) so a succeeded refund can never be recorded without its audit. The
authenticated admin is the ONLY source of actor identity; no actor id is read
from a request body.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.rbac import P, require, require_b2c_access
from app.database.session import get_db
from app.models_customer import AdminAuditOutcome
from app.models_v2 import User
from app.services import customer_admin_audit_service as b2c_audit
from app.services import customer_refund_service as refund_svc
from app.services import zero_cancellation_admin_service as admin_svc
from app.services.zero_cancellation_claim_service import ZeroCancellationClaimError

router = APIRouter(
    prefix="/api/admin/zero-cancellation-claims",
    tags=["admin-zero-cancellation-claims"],
    dependencies=[Depends(require_b2c_access())],
)

_ENTITY = "customer_zero_cancellation_claim"


class ReasonPayload(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


def _zc_http(exc: ZeroCancellationClaimError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": str(exc)})


def _refund_http(exc: refund_svc.RefundError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": str(exc)})


# ---------------------------------------------------------------------------
# Reads (refund.view)
# ---------------------------------------------------------------------------
@router.get("", summary="List Zero Cancellation claims", description="Requires `refund.view`.")
def list_claims(
    status_filter: Optional[str] = Query(None, alias="status"),
    customer_id: Optional[int] = Query(None),
    protection_ref: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    items, total = admin_svc.list_claims(
        db, customer_id=customer_id, status=status_filter,
        protection_ref=protection_ref, page=page, page_size=page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{claim_ref}", summary="Claim detail", description="Requires `refund.view`.",
            responses={404: {"description": "No such claim."}})
def get_claim(claim_ref: str, db: Session = Depends(get_db), _: User = Depends(require(P.REFUND_VIEW))):
    detail = admin_svc.get_claim_detail(db, claim_ref)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    return detail


@router.get("/{claim_ref}/history", summary="Decision log + refund attempts",
            description="Requires `refund.view`.")
def get_history(claim_ref: str, db: Session = Depends(get_db), _: User = Depends(require(P.REFUND_VIEW))):
    try:
        return admin_svc.claim_history(db, claim_ref)
    except ZeroCancellationClaimError as exc:
        raise _zc_http(exc)


# ---------------------------------------------------------------------------
# Decisions (maker-checker) — authenticated actor only
# ---------------------------------------------------------------------------
@router.post("/{claim_ref}/submit-review", summary="Submit a claim for approval (maker)",
             description="Requires `refund.execute`.")
def submit_review(claim_ref: str, db: Session = Depends(get_db),
                  user: User = Depends(require(P.REFUND_EXECUTE))):
    try:
        claim = admin_svc.submit_for_review(db, claim_ref, user)
    except ZeroCancellationClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.submit_review", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _zc_http(exc)
    b2c_audit.record_independently(
        admin=user, action="zero_cancellation_claim.submit_review", outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY, entity_id=claim_ref,
        new={"status": claim.status, "reviewed_by_user_id": claim.reviewed_by_user_id})
    return {"claim_ref": claim.claim_ref, "status": claim.status, "benefit_minor": claim.benefit_minor,
            "message": "Claim submitted for approval."}


@router.post("/{claim_ref}/approve", summary="Approve a reviewed claim (independent checker)",
             description="Requires `refund.authorize`. The approver must not be the reviewer.")
def approve(claim_ref: str, db: Session = Depends(get_db),
            user: User = Depends(require(P.REFUND_AUTHORIZE))):
    try:
        claim = admin_svc.approve_claim(db, claim_ref, user)
    except ZeroCancellationClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.approve", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _zc_http(exc)
    b2c_audit.record_independently(
        admin=user, action="zero_cancellation_claim.approve", outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY, entity_id=claim_ref,
        new={"status": claim.status, "benefit_minor": claim.benefit_minor,
             "approved_by_user_id": claim.approved_by_user_id})
    return {"claim_ref": claim.claim_ref, "status": claim.status, "benefit_minor": claim.benefit_minor,
            "message": "Claim approved. Ready for payout initiation (not yet paid)."}


@router.post("/{claim_ref}/reject", summary="Reject a pre-approval claim",
             description="Requires `refund.execute` or `refund.authorize`. Reason is mandatory.")
def reject(claim_ref: str, payload: ReasonPayload, db: Session = Depends(get_db),
           user: User = Depends(require(P.REFUND_EXECUTE, P.REFUND_AUTHORIZE))):
    try:
        claim = admin_svc.reject_claim(db, claim_ref, user, reason=payload.reason)
    except ZeroCancellationClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.reject", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _zc_http(exc)
    b2c_audit.record_independently(
        admin=user, action="zero_cancellation_claim.reject", outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY, entity_id=claim_ref,
        new={"status": claim.status, "rejection_reason": claim.rejection_reason})
    return {"claim_ref": claim.claim_ref, "status": claim.status, "message": "Claim rejected."}


@router.post("/{claim_ref}/reverse", summary="Reverse an approved (not-yet-paid) claim",
             description="Requires `refund.authorize`. Reason is mandatory. Preserves the approval record.")
def reverse(claim_ref: str, payload: ReasonPayload, db: Session = Depends(get_db),
            user: User = Depends(require(P.REFUND_AUTHORIZE))):
    try:
        claim = admin_svc.reverse_approval(db, claim_ref, user, reason=payload.reason)
    except ZeroCancellationClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.reverse", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _zc_http(exc)
    b2c_audit.record_independently(
        admin=user, action="zero_cancellation_claim.reverse", outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY, entity_id=claim_ref,
        new={"status": claim.status, "rejection_reason": claim.rejection_reason,
             "approved_by_user_id": claim.approved_by_user_id})
    return {"claim_ref": claim.claim_ref, "status": claim.status, "message": "Approval reversed."}


@router.post("/{claim_ref}/payout", summary="Initiate benefit payout / acquire reservation (maker)",
             description="Requires `refund.execute`. Creates the durable reservation via the refund "
                         "maker-checker; a different admin authorises the actual refund.")
def payout(claim_ref: str, db: Session = Depends(get_db),
           user: User = Depends(require(P.REFUND_EXECUTE))):
    audit = b2c_audit.success_hook(user, action="zero_cancellation_claim.payout",
                                   entity_type="customer_refund_attempt")
    try:
        attempt, outcome = admin_svc.initiate_payout(db, claim_ref, user, audit=audit)
    except ZeroCancellationClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.payout", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _zc_http(exc)
    except refund_svc.RefundError as exc:
        b2c_audit.record_independently(
            admin=user, action="zero_cancellation_claim.payout", outcome=AdminAuditOutcome.FAILURE,
            entity_type=_ENTITY, entity_id=claim_ref, reason=str(exc))
        raise _refund_http(exc)
    b2c_audit.record_independently(
        admin=user, action="zero_cancellation_claim.payout", outcome=AdminAuditOutcome.SUCCESS,
        entity_type=_ENTITY, entity_id=claim_ref,
        new={"outcome": outcome, "attempt_id": attempt.refund_attempt_id,
             "amount_minor": attempt.amount_minor, "attempt_status": attempt.status})
    return {"claim_ref": claim_ref, "outcome": outcome, "attempt_id": attempt.refund_attempt_id,
            "attempt_number": attempt.attempt_number, "amount_minor": attempt.amount_minor,
            "status": attempt.status}
