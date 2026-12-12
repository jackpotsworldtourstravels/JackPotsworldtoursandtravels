"""Customer-facing cancellation/refund requests — ``/api/customer/
cancellation-requests``. Phase 3 of the B2C Admin Portal build-out.

ADDITIVE, NOT A REPLACEMENT. The existing instant self-cancel endpoints
(``.../bookings/{ref}/cancel`` and its hotel/package siblings) are untouched
and still work exactly as before: a customer who wants to cancel outright
still can, with no admin step. This is a second, distinct path — "ask the
desk to review a cancellation" — for whatever a future screen gates it behind
(past the free-cancellation window, a partial refund, a special fare). No
existing customer-facing behaviour changed to add it.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer, CustomerCancellationRequest, CustomerRefundAttempt
from app.schemas.customer_cancellation import (
    CustomerCancellationList,
    CustomerCancellationSummary,
    CustomerRefundView,
)
from app.schemas.customer_cancellation_admin import CancellationCreate, CancellationDetail
from app.services import customer_cancellation_admin_service as service

router = APIRouter(prefix="/api/customer", tags=["customer-cancellations"])

_ERROR_DETAIL = {
    "not_found": "No such booking on your account.",
    "terminal": "This booking is already cancelled or completed.",
    "duplicate": "A cancellation request is already open for this booking.",
}

#: Customer-facing labels for the request and refund status codes. Kept here, not
#: on the model, because they are presentation — the stored codes never change.
_CANCEL_LABEL = {
    "requested": "Requested — under review",
    "approved": "Approved",
    "rejected": "Rejected",
    "refund_processing": "Refund processing",
    "refunded": "Refunded",
}
_REFUND_LABEL = {
    "pending": "Pending approval",
    "processing": "Processing",
    "succeeded": "Completed",
    "failed": "Failed",
    "manual_required": "Processing",
}


def _refund_view(db: Session, cancellation_ref: str) -> CustomerRefundView | None:
    """The latest refund attempt for a request, reduced to what a customer sees:
    status and amount only — never the provider id, actor or internal notes."""
    row = db.execute(
        select(CustomerRefundAttempt)
        .where(CustomerRefundAttempt.cancellation_ref == cancellation_ref)
        .order_by(CustomerRefundAttempt.attempt_number.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        return None
    return CustomerRefundView(
        status=row.status,
        status_label=_REFUND_LABEL.get(row.status, row.status.replace("_", " ").title()),
        amount=float(row.amount_minor) / 100.0,
        currency=row.currency,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


@router.get(
    "/cancellation-requests",
    response_model=CustomerCancellationList,
    summary="Track your cancellation requests and their refunds",
    description="Requires a customer session. Lists this customer's cancellation requests, "
                "most recent first, with the request status and — where one exists — the refund's "
                "status and amount. Read-only; it moves nothing.",
)
def list_my_cancellation_requests(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    rows = db.execute(
        select(CustomerCancellationRequest)
        .where(CustomerCancellationRequest.customer_id == customer.customer_id)
        .order_by(CustomerCancellationRequest.created_at.desc())
    ).scalars().all()
    items = [
        CustomerCancellationSummary(
            cancellation_ref=r.cancellation_ref,
            booking_ref=r.booking_ref,
            product=r.product,
            status=r.status,
            status_label=_CANCEL_LABEL.get(r.status, r.status.replace("_", " ").title()),
            reason=r.reason,
            refund_amount=float(r.refund_amount) if r.refund_amount is not None else None,
            refund=_refund_view(db, r.cancellation_ref),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
    return CustomerCancellationList(items=items, total=len(items))


@router.post(
    "/cancellation-requests",
    response_model=CancellationDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Ask the desk to review cancelling a booking",
    description="Requires a customer session. Does not cancel the booking itself — an admin reviews it first.",
    responses={404: {"description": "No such booking on this account."},
               400: {"description": "The booking is already cancelled/completed, or a request is already open."}},
)
def create_cancellation_request(
    payload: CancellationCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    result = service.create_request(db, customer, payload.booking_ref, payload.reason)
    if result == "not_found":
        raise HTTPException(status.HTTP_404_NOT_FOUND, _ERROR_DETAIL["not_found"])
    if result in ("terminal", "duplicate"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _ERROR_DETAIL[result])
    return result
