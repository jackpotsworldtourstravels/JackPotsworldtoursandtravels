"""Customer-facing Price Drop Claim endpoints — ``/api/customer/price-drop-claims/*``.

Increment 4: read-only claim visibility for authenticated customers.
Customers can see their own claims and refund status but cannot approve,
reject, or initiate refunds themselves.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import Optional

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer
from app.services import price_drop_claim_service as claim_svc

router = APIRouter(
    prefix="/api/customer/price-drop-claims",
    tags=["customer-price-drop-claims"],
)


@router.get(
    "",
    summary="List my price-drop claims",
    description="Returns claims belonging to the authenticated customer.",
)
def list_my_claims(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    items, total = claim_svc.list_claims(
        db, customer_id=customer.customer_id, status=status_filter,
        page=page, page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get(
    "/{claim_ref}",
    summary="My claim details",
    description="Returns claim details only if it belongs to the authenticated customer.",
    responses={404: {"description": "No such claim."}},
)
def get_my_claim(
    claim_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    claim = claim_svc.get_claim(db, claim_ref)
    if claim is None or claim.customer_id != customer.customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    detail = claim_svc.get_claim_detail(db, claim_ref)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    # Strip admin-only fields
    detail.pop("validation", None)
    detail.pop("monitor_runs", None)
    for a in detail.get("refund_attempts", []):
        a.pop("initiated_by_user_id", None)
        a.pop("approved_by_user_id", None)
        a.pop("failure_reason", None)
    return detail


@router.get(
    "/{claim_ref}/status",
    summary="My claim status and refund history",
    description="Simplified status view for the customer.",
    responses={404: {"description": "No such claim."}},
)
def get_my_claim_status(
    claim_ref: str,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    claim = claim_svc.get_claim(db, claim_ref)
    if claim is None or claim.customer_id != customer.customer_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such claim.")
    history = claim_svc.claim_history(db, claim_ref)
    # Simplify for customer view
    simple_history = [
        {
            "attempt_number": a["attempt_number"],
            "status": a["status"],
            "amount_minor": a["amount_minor"],
            "created_at": a["created_at"],
            "completed_at": a["completed_at"],
        }
        for a in history
    ]
    return {
        "claim_ref": claim.claim_ref,
        "status": claim.status,
        "benefit_minor": claim.benefit_minor,
        "drop_amount_minor": claim.drop_amount_minor,
        "created_at": claim.created_at,
        "refund_history": simple_history,
    }
