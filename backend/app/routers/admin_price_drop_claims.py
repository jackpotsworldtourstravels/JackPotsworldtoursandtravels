"""Admin endpoints for Price Drop Claims — ``/api/admin/price-drop-claims/*``.

Increment 4: claim review, approval, rejection and refund integration.
Follows the same RBAC, audit and response conventions as admin_cancellations.

  refund.view       GET  .../claims                      (list)
  refund.view       GET  .../claims/{ref}                (detail + evidence)
  refund.view       GET  .../claims/{ref}/history        (refund attempts)
  refund.execute    POST .../claims/{ref}/submit-review  (maker submits for review)
  refund.authorize  POST .../claims/{ref}/approve        (checker approves)
  refund.execute|authorize POST .../claims/{ref}/reject  (reject with reason)
  refund.execute    POST .../claims/{ref}/payout         (initiate benefit refund)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Optional

from app.auth.rbac import P, require, require_b2c_access
from app.database.session import get_db
from app.models_customer import AdminAuditOutcome
from app.models_v2 import User
from app.services import customer_admin_audit_service as b2c_audit
from app.services import price_drop_claim_service as claim_svc
from app.services import customer_refund_service as refund_svc

router = APIRouter(
    prefix="/api/admin/price-drop-claims",
    tags=["admin-price-drop-claims"],
    dependencies=[Depends(require_b2c_access)],
)


class RejectPayload(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class PayoutPayload(BaseModel):
    amount: Optional[float] = None


def _claim_http(exc: claim_svc.ClaimError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": str(exc)})


def _refund_http(exc: refund_svc.RefundError) -> HTTPException:
    return HTTPException(status_code=exc.http_status, detail={"code": exc.code, "message": str(exc)})


@router.get(
    "",
    summary="List price-drop claims",
    description="Requires `refund.view`. Filterable by status and customer.",
)
def list_claims(
    status_filter: Optional[str] = Query(None, alias="status"),
    customer_id: Optional[int] = Query(None),
    protection_ref: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    items, total = claim_svc.list_claims(
        db, customer_id=customer_id, status=status_filter,
        protection_ref=protection_ref, page=page, page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get(
    "/{claim_ref}",
    summary="Claim detail with evidence and refund attempts",
    description="Requires `refund.view`.",
    responses={404: {"description": "No such claim."}},
)
def get_claim(
    claim_ref: str,
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    detail = claim_svc.get_claim_detail(db, claim_ref)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    return detail


@router.get(
    "/{claim_ref}/history",
    summary="Refund attempt history for a claim",
    description="Requires `refund.view`.",
)
def get_history(
    claim_ref: str,
    db: Session = Depends(get_db),
    _: User = Depends(require(P.REFUND_VIEW)),
):
    claim = claim_svc.get_claim(db, claim_ref)
    if claim is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    return {"claim_ref": claim_ref, "attempts": claim_svc.claim_history(db, claim_ref)}


@router.post(
    "/{claim_ref}/submit-review",
    summary="Submit a claim for review (maker)",
    description="Requires `refund.execute`. Validates the claim and moves it to pending_review.",
)
def submit_review(
    claim_ref: str,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.REFUND_EXECUTE)),
):
    try:
        claim = claim_svc.submit_for_review(db, claim_ref, user)
    except claim_svc.ClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="price_drop_claim.submit_review", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_price_drop_claim", entity_id=claim_ref, reason=str(exc),
        )
        raise _claim_http(exc)
    b2c_audit.record_independently(
        admin=user, action="price_drop_claim.submit_review", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_price_drop_claim", entity_id=claim_ref,
        new={"status": claim.status},
    )
    return {"claim_ref": claim.claim_ref, "status": claim.status, "message": "Claim submitted for review."}


@router.post(
    "/{claim_ref}/approve",
    summary="Approve a pending claim (checker)",
    description=(
        "Requires `refund.authorize`. The approver must NOT be the same person "
        "who submitted the claim for review (maker-checker)."
    ),
)
def approve_claim(
    claim_ref: str,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.REFUND_AUTHORIZE)),
):
    try:
        claim = claim_svc.approve_claim(db, claim_ref, user)
    except claim_svc.ClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="price_drop_claim.approve", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_price_drop_claim", entity_id=claim_ref, reason=str(exc),
        )
        raise _claim_http(exc)
    b2c_audit.record_independently(
        admin=user, action="price_drop_claim.approve", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_price_drop_claim", entity_id=claim_ref,
        new={"status": claim.status, "benefit_minor": claim.benefit_minor},
    )
    return {"claim_ref": claim.claim_ref, "status": claim.status, "benefit_minor": claim.benefit_minor,
            "message": "Claim approved. Ready for payout initiation."}


@router.post(
    "/{claim_ref}/reject",
    summary="Reject a claim",
    description="Requires `refund.execute` or `refund.authorize`. Reason is mandatory.",
)
def reject_claim(
    claim_ref: str,
    payload: RejectPayload,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.REFUND_EXECUTE, P.REFUND_AUTHORIZE)),
):
    try:
        claim = claim_svc.reject_claim(db, claim_ref, user, reason=payload.reason)
    except claim_svc.ClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="price_drop_claim.reject", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_price_drop_claim", entity_id=claim_ref, reason=str(exc),
        )
        raise _claim_http(exc)
    b2c_audit.record_independently(
        admin=user, action="price_drop_claim.reject", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_price_drop_claim", entity_id=claim_ref,
        new={"status": claim.status, "rejection_reason": claim.rejection_reason},
    )
    return {"claim_ref": claim.claim_ref, "status": claim.status, "message": "Claim rejected."}


@router.post(
    "/{claim_ref}/payout",
    summary="Initiate benefit refund (maker)",
    description=(
        "Requires `refund.execute`. Initiates a benefit refund via the existing "
        "refund maker-checker. The claim must be approved."
    ),
)
def initiate_payout(
    claim_ref: str,
    db: Session = Depends(get_db),
    user: User = Depends(require(P.REFUND_EXECUTE)),
):
    audit = b2c_audit.success_hook(user, action="price_drop_claim.payout", entity_type="customer_refund_attempt")
    try:
        attempt, outcome = claim_svc.initiate_payout(db, claim_ref, user, audit=audit)
    except claim_svc.ClaimError as exc:
        b2c_audit.record_independently(
            admin=user, action="price_drop_claim.payout", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_price_drop_claim", entity_id=claim_ref, reason=str(exc),
        )
        raise _claim_http(exc)
    except refund_svc.RefundError as exc:
        b2c_audit.record_independently(
            admin=user, action="price_drop_claim.payout", outcome=AdminAuditOutcome.FAILURE,
            entity_type="customer_price_drop_claim", entity_id=claim_ref, reason=str(exc),
        )
        raise _refund_http(exc)
    b2c_audit.record_independently(
        admin=user, action="price_drop_claim.payout", outcome=AdminAuditOutcome.SUCCESS,
        entity_type="customer_price_drop_claim", entity_id=claim_ref,
        new={"outcome": outcome, "attempt_id": attempt.refund_attempt_id},
    )
    return {
        "claim_ref": claim_ref,
        "outcome": outcome,
        "attempt_id": attempt.refund_attempt_id,
        "attempt_number": attempt.attempt_number,
        "amount_minor": attempt.amount_minor,
        "status": attempt.status,
    }
